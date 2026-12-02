from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from django.db import IntegrityError, close_old_connections, transaction
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from accounts.models import User
from .models import FoodListing, Reservation


def make_user(username, role):
    return User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='Test-Only-7291!',
        first_name='Test',
        last_name='User',
        contact_number='09912345678',
        location='Cebu',
        role=role,
    )


def make_listing(donor, **changes):
    values = {
        'name': 'Vegetable meals',
        'description': 'Freshly cooked food.',
        'category': 'COOKED',
        'quantity': 5,
        'unit': 'portions',
        'pickup_location': 'Community hall',
        'available_from': timezone.now() - timedelta(hours=1),
        'expires_at': timezone.now() + timedelta(hours=4),
    }
    values.update(changes)
    return FoodListing.objects.create(donor=donor, **values)


class ReservationWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.donor = make_user('reservation_owner', User.Role.DONOR)
        cls.other_donor = make_user('reservation_other', User.Role.DONOR)
        cls.recipient = make_user('reservation_recipient', User.Role.RECIPIENT)
        cls.other_recipient = make_user('reservation_other_recipient', User.Role.RECIPIENT)
        cls.admin = make_user('reservation_admin', User.Role.ADMIN)
        cls.listing = make_listing(cls.donor)

    def url(self, action, listing=None):
        args = [] if action == 'list' else [(listing or self.listing).pk]
        return reverse(f'listings:{action}', args=args)

    def test_recipient_reserves_and_owner_confirms_collection(self):
        self.client.force_login(self.recipient)
        response = self.client.post(self.url('reserve'), follow=True)
        self.assertContains(response, 'Food listing reserved.')
        self.listing.refresh_from_db()
        reservation = Reservation.objects.get(listing=self.listing)
        self.assertEqual(self.listing.status, FoodListing.Status.RESERVED)
        self.assertEqual(reservation.recipient, self.recipient)
        self.assertIsNone(reservation.collected_at)
        self.assertContains(self.client.get(self.url('list')), 'No food listings found')
        self.assertContains(self.client.get(self.url('detail')), 'This food is reserved for you')

        self.client.force_login(self.donor)
        self.assertContains(self.client.get(self.url('detail')), 'Confirm collection')
        for action in ['update', 'delete']:
            self.assertEqual(self.client.get(self.url(action)).status_code, 404)
        response = self.client.post(self.url('confirm_collection'), follow=True)
        self.assertContains(response, 'Collection confirmed.')
        self.listing.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(self.listing.status, FoodListing.Status.COMPLETED)
        self.assertIsNotNone(reservation.collected_at)
        self.assertEqual(
            list(self.listing.status_history.values_list('previous_status', 'new_status')),
            [
                (FoodListing.Status.AVAILABLE, FoodListing.Status.RESERVED),
                (FoodListing.Status.RESERVED, FoodListing.Status.COMPLETED),
            ],
        )

        self.client.force_login(self.recipient)
        self.assertContains(self.client.get(self.url('detail')), 'The donor confirmed this collection')

    def test_reservation_and_collection_permissions_are_role_and_owner_scoped(self):
        self.client.force_login(self.donor)
        self.assertEqual(self.client.post(self.url('reserve')).status_code, 403)
        self.assertEqual(self.client.post(self.url('confirm_collection')).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url('reserve')).status_code, 403)
        self.client.force_login(self.recipient)
        self.assertEqual(self.client.post(self.url('confirm_collection')).status_code, 403)

        self.client.post(self.url('reserve'))
        self.client.force_login(self.other_donor)
        self.assertEqual(self.client.post(self.url('confirm_collection')).status_code, 404)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, FoodListing.Status.RESERVED)

    def test_second_reservation_is_rejected_and_database_enforces_uniqueness(self):
        self.client.force_login(self.recipient)
        self.client.post(self.url('reserve'))
        self.client.force_login(self.other_recipient)
        response = self.client.post(self.url('reserve'), follow=True)
        self.assertContains(response, 'This food listing is no longer available to reserve.')
        self.assertEqual(Reservation.objects.filter(listing=self.listing).count(), 1)
        self.assertEqual(self.client.get(self.url('detail')).status_code, 404)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Reservation.objects.create(listing=self.listing, recipient=self.other_recipient)

    def test_unavailable_or_ineligible_listing_cannot_be_reserved(self):
        self.client.force_login(self.recipient)
        for changes in [
            {'status': FoodListing.Status.COMPLETED},
            {'available_from': timezone.now() + timedelta(hours=1)},
            {'expires_at': timezone.now() - timedelta(minutes=1)},
        ]:
            with self.subTest(changes=changes):
                defaults = {
                    'status': FoodListing.Status.AVAILABLE,
                    'available_from': timezone.now() - timedelta(hours=1),
                    'expires_at': timezone.now() + timedelta(hours=4),
                }
                defaults.update(changes)
                FoodListing.objects.filter(pk=self.listing.pk).update(**defaults)
                response = self.client.post(self.url('reserve'), follow=True)
                self.assertContains(response, 'This food listing is no longer available to reserve.')
                self.assertFalse(Reservation.objects.filter(listing=self.listing).exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, FoodListing.Status.AVAILABLE)

    def test_reservation_and_collection_require_csrf_and_post(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.recipient)
        self.assertEqual(client.get(self.url('reserve')).status_code, 405)
        client.get(self.url('detail'))
        self.assertEqual(client.post(self.url('reserve')).status_code, 403)
        token = client.cookies['csrftoken'].value
        self.assertEqual(client.post(self.url('reserve'), {'csrfmiddlewaretoken': token}).status_code, 302)

        client.force_login(self.donor)
        self.assertEqual(client.get(self.url('confirm_collection')).status_code, 405)
        client.get(self.url('detail'))
        self.assertEqual(client.post(self.url('confirm_collection')).status_code, 403)
        token = client.cookies['csrftoken'].value
        response = client.post(self.url('confirm_collection'), {'csrfmiddlewaretoken': token})
        self.assertEqual(response.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, FoodListing.Status.COMPLETED)


class ReservationRaceTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update', 'has_select_for_update_of')
    def test_concurrent_recipients_cannot_reserve_the_same_listing(self):
        donor = make_user('race_owner', User.Role.DONOR)
        recipients = [
            make_user('race_recipient_one', User.Role.RECIPIENT),
            make_user('race_recipient_two', User.Role.RECIPIENT),
        ]
        listing = make_listing(donor)
        start = Barrier(2)

        def reserve(recipient):
            close_old_connections()
            try:
                client = Client()
                client.force_login(recipient)
                start.wait(timeout=10)
                response = client.post(reverse('listings:reserve', args=[listing.pk]))
                return response.status_code, [str(message) for message in response.wsgi_request._messages]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, recipients))

        self.assertEqual([status for status, _ in results], [302, 302])
        messages = [message for _, response_messages in results for message in response_messages]
        self.assertCountEqual(
            messages,
            [
                'Food listing reserved. Coordinate pickup with the donor.',
                'This food listing is no longer available to reserve.',
            ],
        )
        listing.refresh_from_db()
        self.assertEqual(listing.status, FoodListing.Status.RESERVED)
        self.assertEqual(Reservation.objects.filter(listing=listing).count(), 1)
