"""PD3 release coverage for hostile input, HTTP security and outages."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from django.db import DatabaseError, OperationalError, close_old_connections, transaction
from django.db.models.signals import pre_delete
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils.html import escape
from .models import FoodListing
from .test_pd3_integrity import data, make_user


@override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
class ReleaseBoundaryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user('release_owner')
        cls.other = make_user('release_other')
        cls.listing = FoodListing.objects.create(donor=cls.owner, **data())

    def setUp(self):
        self.client.force_login(self.owner)

    def url(self, action, pk=None):
        return reverse('listings:'+action, args=[self.listing.pk if pk is None else pk])

    def test_missing_and_out_of_range_ids_return_custom_404(self):
        for pk in [0, 999999999, 10**100]:
            for action in ['detail', 'update', 'delete']:
                with self.subTest(pk=pk, action=action):
                    response = self.client.get(self.url(action, pk))
                    self.assertEqual(response.status_code, 404)
                    self.assertTemplateUsed(response, '404.html')
        self.assertTrue(FoodListing.objects.filter(pk=self.listing.pk).exists())

    def test_empty_listing_submission_does_not_save(self):
        response = self.client.post(reverse('listings:create'), {})
        self.assertTrue(response.context['form'].is_bound)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(FoodListing.objects.count(), 1)

    def test_whitespace_only_text_is_rejected(self):
        for field in ['name', 'description', 'unit', 'pickup_location']:
            response = self.client.post(reverse('listings:create'), data(**{field:'   '}))
            self.assertIn(field, response.context['form'].errors)
        self.assertEqual(FoodListing.objects.count(), 1)

    def test_oversized_text_and_fractional_quantity_are_rejected(self):
        for field, value in [('name','x'*151), ('description','x'*2001),
                             ('unit','x'*41), ('pickup_location','x'*201), ('quantity','1.5')]:
            with self.subTest(field=field):
                response = self.client.post(reverse('listings:create'), data(**{field:value}))
                self.assertIn(field, response.context['form'].errors)
        self.assertEqual(FoodListing.objects.count(), 1)

    def test_user_html_is_escaped_in_all_listing_text_fields(self):
        payload = '<script>alert(9)</script>'
        FoodListing.objects.filter(pk=self.listing.pk).update(
            name=payload, description=payload, unit=payload, pickup_location=payload)
        response = self.client.get(self.url('detail'))
        self.assertContains(response, escape(payload), count=5)
        self.assertNotContains(response, payload)

    def test_search_injection_is_literal_text(self):
        FoodListing.objects.create(donor=self.other, **data(name='Private other food'))
        response = self.client.get(reverse('listings:list'), {'q': "' OR 1=1 --"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 0)
        self.assertEqual(FoodListing.objects.count(), 2)

    def test_valid_csrf_allows_owner_update(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        client.get(self.url('update'))
        token = client.cookies['csrftoken'].value
        response = client.post(self.url('update'), data(name='CSRF verified', csrfmiddlewaretoken=token))
        self.assertEqual(response.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.name, 'CSRF verified')

    def test_valid_csrf_cannot_bypass_ownership(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.other)
        client.get(reverse('listings:create'))
        token = client.cookies['csrftoken'].value
        for action in ['update', 'delete']:
            response = client.post(self.url(action), data(csrfmiddlewaretoken=token))
            self.assertEqual(response.status_code, 404)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.donor_id, self.owner.pk)

    def test_missing_csrf_blocks_all_listing_mutations(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for url in [reverse('listings:create'), self.url('update'), self.url('delete')]:
            self.assertEqual(client.post(url, data()).status_code, 403)
        self.assertEqual(FoodListing.objects.count(), 1)

    def test_unsupported_methods_cannot_mutate(self):
        before = FoodListing.objects.values().get(pk=self.listing.pk)
        for method in ['put', 'patch', 'delete']:
            for url in [reverse('listings:create'), self.url('update'), self.url('delete')]:
                response = getattr(self.client, method)(url, '{}', content_type='application/json')
                self.assertEqual(response.status_code, 405)
        self.assertEqual(FoodListing.objects.values().get(pk=self.listing.pk), before)

    def test_logged_out_session_cannot_mutate(self):
        self.client.post(reverse('logout'))
        for action in ['update', 'delete']:
            response = self.client.post(self.url(action), data())
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.url.startswith(reverse('login')))
        self.assertTrue(FoodListing.objects.filter(pk=self.listing.pk).exists())

    def test_listing_outage_hides_database_details(self):
        self.client.raise_request_exception = False
        with patch('listings.views.visible_listings', side_effect=OperationalError('PRIVATE-DB-HOST')):
            response = self.client.get(reverse('listings:list'))
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, '500.html')
        self.assertNotContains(response, 'PRIVATE-DB-HOST', status_code=500)
        self.assertNotContains(response, 'Traceback', status_code=500)

    def test_login_database_outage_returns_custom_500(self):
        self.client.logout()
        self.client.raise_request_exception = False
        with patch('accounts.backends.User.objects.get', side_effect=OperationalError('PRIVATE-LOGIN-DB')):
            response = self.client.post(reverse('login'), {'username':'someone', 'password':'Test-Only-7291!'})
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, '500.html')
        self.assertNotContains(response, 'PRIVATE-LOGIN-DB', status_code=500)

    def test_registration_database_outage_returns_custom_500(self):
        self.client.logout()
        self.client.raise_request_exception = False
        with patch('accounts.forms.RegistrationForm.clean_username', side_effect=OperationalError('PRIVATE-REGISTER-DB')):
            response = self.client.post(reverse('register'), {'username':'new_person'})
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, '500.html')
        self.assertNotContains(response, 'PRIVATE-REGISTER-DB', status_code=500)


class DeleteLockTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update_nowait', 'has_select_for_update_of')
    def test_delete_holds_lock_before_removing_row(self):
        owner = make_user('delete_lock_owner')
        listing = FoodListing.objects.create(donor=owner, **data())
        self.client.force_login(owner)
        attempts = []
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
        def check_lock(sender, instance, **kwargs):
            with ThreadPoolExecutor(max_workers=1) as pool:
                attempts.append(pool.submit(competing_lock).result(timeout=10))
        pre_delete.connect(check_lock, sender=FoodListing)
        try:
            response = self.client.post(reverse('listings:delete', args=[listing.pk]))
        finally:
            pre_delete.disconnect(check_lock, sender=FoodListing)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(attempts, ['55P03'])
        self.assertFalse(FoodListing.objects.filter(pk=listing.pk).exists())
