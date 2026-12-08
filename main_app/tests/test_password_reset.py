from datetime import datetime, timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client, override_settings

from colleges.tests.base import HOST_A, HOST_B, TwoCollegeTestCase


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTenantTests(TwoCollegeTestCase):
    def setUp(self):
        super().setUp()
        mail.get_connection()  # initialise the locmem outbox before clearing it
        mail.outbox.clear()

    def test_reset_email_uses_the_requesting_college_host(self):
        email = 'same-person@example.test'
        self.make_user(self.college_a, email, '3', 'Asha', 'Alpha')
        self.make_user(self.college_b, email, '3', 'Bala', 'Beta')

        response_a = Client(HTTP_HOST=HOST_A).post('/accounts/password_reset/', {'email': email})
        response_b = Client(HTTP_HOST=HOST_B).post('/accounts/password_reset/', {'email': email})

        self.assertEqual(response_a.status_code, 302)
        self.assertEqual(response_b.status_code, 302)
        self.assertEqual(response_a.url, response_b.url)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(f'http://{HOST_A}/accounts/reset/', mail.outbox[0].body)
        self.assertNotIn(HOST_B, mail.outbox[0].body)
        self.assertIn(f'http://{HOST_B}/accounts/reset/', mail.outbox[1].body)
        self.assertNotIn(HOST_A, mail.outbox[1].body)

    def test_an_email_known_only_to_another_college_sends_nothing(self):
        email = 'private-to-a@example.test'
        self.make_user(self.college_a, email, '3', 'Asha', 'Alpha')

        response = Client(HTTP_HOST=HOST_B).post('/accounts/password_reset/', {'email': email})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

    def test_reset_token_expires_after_the_promised_24_hours(self):
        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 60 * 60 * 24)
        user = self.make_user(self.college_a, 'expires@example.test', '3', 'Esha', 'Student')
        token = default_token_generator.make_token(user)

        self.assertTrue(default_token_generator.check_token(user, token))
        future = datetime.now() + timedelta(hours=24, seconds=1)
        with patch.object(default_token_generator, '_now', return_value=future):
            self.assertFalse(default_token_generator.check_token(user, token))
