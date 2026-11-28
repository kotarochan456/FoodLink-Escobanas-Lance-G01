"""Regression coverage for PD3 validation and production error responses."""
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import PROFILE_FIELDS
from .models import User


class EmptySubmissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='pd3_owner', email='pd3@example.com', password='Test-Only-7291!',
            first_name='Test', last_name='Owner', contact_number='09912345678',
            location='Cebu', role=User.Role.DONOR,
        )

    def test_empty_registration_shows_errors_without_creating_account(self):
        before = User.objects.count()
        response = self.client.post(reverse('register'), {})
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertTrue(form.is_bound)
        for field in (*PROFILE_FIELDS, 'role', 'password1', 'password2'):
            self.assertIn(field, form.errors)
        self.assertContains(response, 'This field is required.')
        self.assertEqual(User.objects.count(), before)

    def test_empty_profile_shows_errors_without_changing_account(self):
        self.client.force_login(self.user)
        before = User.objects.values().get(pk=self.user.pk)
        response = self.client.post(reverse('profile_edit'), {})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].is_bound)
        for field in PROFILE_FIELDS:
            self.assertIn(field, response.context['form'].errors)
        self.assertContains(response, 'This field is required.')
        self.assertEqual(User.objects.values().get(pk=self.user.pk), before)

    def test_initial_registration_has_no_validation_errors(self):
        response = self.client.get(reverse('register'))
        self.assertFalse(response.context['form'].is_bound)
        self.assertFalse(response.context['form'].errors)

    def test_initial_profile_keeps_saved_values_without_errors(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('profile_edit'))
        form = response.context['form']
        self.assertFalse(form.is_bound)
        self.assertEqual(form.initial['email'], self.user.email)
        self.assertFalse(form.errors)


@override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
class ProductionErrorTests(TestCase):
    def test_unknown_url_uses_custom_404_without_debug_details(self):
        response = self.client.get('/pd3-page-that-does-not-exist/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'error-code', status_code=404)
        self.assertNotContains(response, 'Using the URLconf', status_code=404)

    def test_invalid_listing_id_uses_custom_404(self):
        response = self.client.get('/food/not-an-integer/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')

    def test_unexpected_exception_returns_custom_500_without_details(self):
        self.client.raise_request_exception = False
        with patch('accounts.views.RegistrationForm', side_effect=RuntimeError('PRIVATE-PD3-DETAIL')):
            response = self.client.get(reverse('register'))
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, '500.html')
        self.assertContains(response, 'Something went wrong', status_code=500)
        self.assertNotContains(response, 'PRIVATE-PD3-DETAIL', status_code=500)
        self.assertNotContains(response, 'Traceback', status_code=500)

    def test_500_page_does_not_depend_on_url_reversing(self):
        from django.template.loader import render_to_string
        with patch('django.urls.reverse', side_effect=RuntimeError('URL failure')):
            html = render_to_string('500.html')
        self.assertIn('Something went wrong', html)
        self.assertIn('href="/"', html)
