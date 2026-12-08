from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_tenants.utils import tenant_context

from colleges.tests.base import HOST_A, TwoCollegeTestCase


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AccountSetupEmailTests(TwoCollegeTestCase):
    def setUp(self):
        super().setUp()
        mail.get_connection()
        mail.outbox.clear()
        self.admin = self.make_user(self.college_a, 'admin@a.in', '1', 'Ada', 'Admin')
        self.client_admin = self.client_for(self.college_a, self.admin)

    def make_pending_user(self, email='pending@a.in'):
        user = self.make_user(self.college_a, email, '3', 'Pending', 'Student')
        with tenant_context(self.college_a):
            user.set_unusable_password()
            user.save(update_fields=['password'])
        return user

    def test_admin_can_send_one_time_setup_link_to_pending_student(self):
        user = self.make_pending_user()
        path = reverse('send_account_setup_email', args=[user.pk])

        response = self.client_admin.post(path, {'confirmed_email': 'yes'})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('manage_student'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('http://%s/accounts/reset/' % HOST_A, mail.outbox[0].body)
        self.assertIn(user.email, mail.outbox[0].to)
        self.assertNotIn(user.first_name, mail.outbox[0].body)

        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        confirm_url = reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token})
        set_password_url = reverse(
            'password_reset_confirm', kwargs={'uidb64': uidb64, 'token': 'set-password'})
        public_client = Client(HTTP_HOST=HOST_A)
        page = public_client.get(confirm_url, follow=True)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.redirect_chain[-1][0], set_password_url)

        new_password = 'An-even-better-password-42'  # pragma: allowlist secret
        changed = public_client.post(
            set_password_url,
            {'new_password1': new_password, 'new_password2': new_password},
            follow=True,
        )
        self.assertEqual(changed.status_code, 200)
        with tenant_context(self.college_a):
            user.refresh_from_db()
            self.assertTrue(user.check_password(new_password))
            self.assertTrue(user.has_usable_password())
            self.assertFalse(default_token_generator.check_token(user, token))

    def test_email_address_must_be_confirmed_by_college_admin_before_send(self):
        user = self.make_pending_user()

        response = self.client_admin.post(
            reverse('send_account_setup_email', args=[user.pk]), {})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

    def test_account_with_password_cannot_receive_setup_email(self):
        user = self.make_user(self.college_a, 'active@a.in', '3', 'Active', 'Student')

        response = self.client_admin.post(
            reverse('send_account_setup_email', args=[user.pk]), {'confirmed_email': 'yes'})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)
