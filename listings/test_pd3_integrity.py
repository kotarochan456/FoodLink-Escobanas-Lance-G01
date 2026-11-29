"""PD3 access, persistence and concurrent-mutation regression coverage."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from django.db import DatabaseError, IntegrityError, close_old_connections, transaction
from django.db.models.deletion import ProtectedError
from django.db.models.signals import post_save
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from accounts.models import User
from .forms import FoodListingForm
from .models import FoodListing
from .views import visible_listings


def make_user(name, role='DONOR'):
    return User.objects.create_user(username=name, email=name+'@example.com',
        password='Test-Only-7291!', first_name='Test', last_name='User',
        contact_number='09912345678', location='Cebu', role=role)


def data(**changes):
    result = dict(name='Fresh meals', description='Contains soy.', category='COOKED',
        quantity=5, unit='portions', pickup_location='Cebu', status='AVAILABLE',
        available_from=timezone.now()-timedelta(hours=1),
        expires_at=timezone.now()+timedelta(hours=4))
    result.update(changes)
    return result


class AccessIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user('integrity_owner')
        cls.other = make_user('integrity_other')
        cls.reader = make_user('integrity_reader', 'RECIPIENT')
        cls.listing = FoodListing.objects.create(donor=cls.owner, **data())

    def url(self, action):
        return reverse('listings:'+action, args=[self.listing.pk])

    def test_invalid_category_update_cannot_bypass_form(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FoodListing.objects.filter(pk=self.listing.pk).update(category='INVALID')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.category, 'COOKED')

    def test_invalid_category_insert_cannot_bypass_form(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FoodListing.objects.create(donor=self.owner, **data(category='INVALID'))
        self.assertEqual(FoodListing.objects.count(), 1)

    def test_donor_with_listings_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.owner.delete()
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertTrue(FoodListing.objects.filter(pk=self.listing.pk).exists())

    def test_invalid_update_preserves_all_saved_fields(self):
        self.client.force_login(self.owner)
        before = FoodListing.objects.values().get(pk=self.listing.pk)
        response = self.client.post(self.url('update'), data(quantity=-5, name='Bad edit'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('quantity', response.context['form'].errors)
        self.assertEqual(FoodListing.objects.values().get(pk=self.listing.pk), before)

    def test_cross_owner_posts_do_not_modify_or_delete(self):
        self.client.force_login(self.other)
        before = FoodListing.objects.values().get(pk=self.listing.pk)
        for action in ['update', 'delete']:
            self.assertEqual(self.client.post(self.url(action), data(donor=self.other.pk)).status_code, 404)
            self.assertEqual(FoodListing.objects.values().get(pk=self.listing.pk), before)

    def test_recipient_payload_cannot_escalate_role_or_ownership(self):
        self.client.force_login(self.reader)
        for action in ['update', 'delete']:
            self.assertEqual(self.client.post(self.url(action),
                data(role='ADMIN', donor=self.reader.pk)).status_code, 403)
        self.reader.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.reader.role, 'RECIPIENT')
        self.assertEqual(self.listing.donor_id, self.owner.pk)

    def test_get_edit_and_delete_do_not_mutate(self):
        self.client.force_login(self.owner)
        before = FoodListing.objects.values().get(pk=self.listing.pk)
        for action in ['update', 'delete']:
            self.assertEqual(self.client.get(self.url(action), data(name='Injected')).status_code, 200)
            self.assertEqual(FoodListing.objects.values().get(pk=self.listing.pk), before)

    def test_repeated_delete_keeps_other_records(self):
        other = FoodListing.objects.create(donor=self.owner, **data(name='Keep me'))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url('delete')).status_code, 302)
        self.assertEqual(self.client.post(self.url('delete')).status_code, 404)
        self.assertTrue(FoodListing.objects.filter(pk=other.pk).exists())

    def test_stale_edit_does_not_recreate_deleted_listing(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url('update')).status_code, 200)
        FoodListing.objects.filter(pk=self.listing.pk).delete()
        self.assertEqual(self.client.post(self.url('update'), data()).status_code, 404)
        self.assertFalse(FoodListing.objects.filter(pk=self.listing.pk).exists())

    def test_owner_access_does_not_add_per_row_queries(self):
        FoodListing.objects.create(donor=self.other, **data())
        with self.assertNumQueries(1):
            names = [row.donor.username for row in visible_listings(self.reader)]
        self.assertCountEqual(names, [self.owner.username, self.other.username])

    def test_refresh_after_create_redirect_does_not_duplicate(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('listings:create'), data())
        self.assertEqual(response.status_code, 302)
        count = FoodListing.objects.count()
        for _ in range(2):
            self.assertEqual(self.client.get(response.url).status_code, 200)
        self.assertEqual(FoodListing.objects.count(), count)

    def test_failure_after_update_rolls_back(self):
        self.client.force_login(self.owner)
        def fail(sender, **kwargs):
            raise RuntimeError('Simulated follow-up failure')
        post_save.connect(fail, sender=FoodListing)
        try:
            with self.assertRaisesMessage(RuntimeError, 'Simulated follow-up failure'):
                self.client.post(self.url('update'), data(name='Must roll back'))
        finally:
            post_save.disconnect(fail, sender=FoodListing)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.name, 'Fresh meals')


class ConcurrentMutationTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update_nowait', 'has_select_for_update_of')
    def test_update_blocks_competing_lock_and_releases_after_save(self):
        owner = make_user('locking_owner')
        listing = FoodListing.objects.create(donor=owner, **data())
        self.client.force_login(owner)
        original_save = FoodListingForm.save
        def competing_lock():
            close_old_connections()
            try:
                with transaction.atomic():
                    FoodListing.objects.select_for_update(nowait=True).get(pk=listing.pk)
                return 'acquired'
            except DatabaseError as exc:
                return getattr(exc.__cause__, 'sqlstate', None)
            finally:
                close_old_connections()
        def save_with_competitor(form, *args, **kwargs):
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(pool.submit(competing_lock).result(timeout=10), '55P03')
            return original_save(form, *args, **kwargs)
        with patch.object(FoodListingForm, 'save', save_with_competitor):
            response = self.client.post(reverse('listings:update', args=[listing.pk]), data(name='Saved with lock'))
        self.assertEqual(response.status_code, 302)
        listing.refresh_from_db()
        self.assertEqual(listing.name, 'Saved with lock')
        self.assertEqual(competing_lock(), 'acquired')
