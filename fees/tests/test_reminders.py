"""Checks 1-12 of docs/FEE_REMINDERS_ACCEPTANCE.md: WhatsApp fee reminders.

World: fees/tests/base.py (stud1 and stud2 in batch 1, charged; instalment 1 due 15 Jul 2026, Rs 42,000 each, fine Rs 50/day
up to Rs 1,000) plus g_sib, the consenting primary guardian of both, and g_three of stud3 (another batch, no fees).
WhatsApp is replaced by a recorder; no test touches the network.
"""
import datetime
import os
from unittest import mock

from cryptography.fernet import Fernet
from django.test import Client, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from colleges.tests.base import HOST_A
from main_app import whatsapp

from .base import D, FeesWorld

DUE = D(2026, 7, 15)
KEY = Fernet.generate_key().decode()


def at(day, hour=10, minute=30):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))


@override_settings(FIELD_ENCRYPTION_KEYS=[KEY], FIELD_ENCRYPTION_KEY='', RAZORPAY_MODE='test')
class ReminderWorld(FeesWorld):
    def setUp(self):
        super().setUp()
        from main_app.models import Guardian, StudentGuardian
        from messaging.models import DigestSettings
        env = mock.patch.dict(os.environ, {'WHATSAPP_PHONE_NUMBER_ID': '111', 'WHATSAPP_ACCESS_TOKEN': 'platform-token-1234'})  # pragma: allowlist secret
        env.start()
        self.addCleanup(env.stop)
        self.sent = []
        transport = mock.patch('main_app.whatsapp._transport', side_effect=self.fake_transport)
        transport.start()
        self.addCleanup(transport.stop)
        with self.tenant():
            self.g_sib = Guardian.objects.create(full_name='Mr Sib', phone='+919000000001', whatsapp_consent='yes')
            self.g_three = Guardian.objects.create(full_name='Mrs Three', phone='+919000000003', whatsapp_consent='yes')
            for student, guardian in ((self.s1, self.g_sib), (self.s2, self.g_sib), (self.s3, self.g_three)):
                StudentGuardian.objects.create(student=student, guardian=guardian, relation='father', is_primary=True)
            DigestSettings.objects.update_or_create(pk=1, defaults={'fee_enabled': True, 'fee_dry_run': False})
        self.charge()

    def fake_transport(self, phone, name, language, params, credentials):
        self.sent.append((phone, name, language, list(params)))
        return whatsapp.Sent(wamid='wamid.fee.%d' % len(self.sent), category='utility')

    def run_day(self, day, send=True, college=None):
        from messaging import services
        with tenant_context(college or self.college_a):
            run, ids = services.start_run(now=at(day), kind=services.FEES)
            if send:
                for message_id in ids:
                    services.send_message(message_id)
        return run, ids

    def messages(self, **filters):
        from messaging.models import DigestMessage
        with self.tenant():
            return list(DigestMessage.objects.filter(kind='fee_reminder', **filters).order_by('pk'))

    def settings(self, **values):
        from messaging.models import DigestSettings
        with self.tenant():
            DigestSettings.objects.filter(pk=1).update(**values)

    def with_razorpay(self):
        from fees import razorpay
        with self.tenant():
            razorpay.save_keys('rzp_test_AAAA1111', 'secret-a', 'hook-a')


class SafetyTests(ReminderWorld):
    def test_01_no_consent_no_message_even_if_withdrawn_after_the_list_was_built(self):
        from main_app.models import Guardian
        from messaging import services
        with self.tenant():
            Guardian.objects.filter(pk=self.g_sib.pk).update(whatsapp_consent='no')
        self.run_day(DUE + datetime.timedelta(days=1))
        self.assertEqual(self.sent, [])
        self.assertEqual([m.status for m in self.messages()], ['skipped_no_consent'])
        with self.tenant():
            Guardian.objects.filter(pk=self.g_sib.pk).update(whatsapp_consent='yes')
        _, ids = self.run_day(DUE + datetime.timedelta(days=8), send=False)
        with self.tenant():
            Guardian.objects.filter(pk=self.g_sib.pk).update(whatsapp_consent='no')
            services.send_message(ids[0])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.messages(digest_date=DUE + datetime.timedelta(days=8))[0].status, 'skipped_no_consent')

    def test_02_college_b_never_reads_or_messages_college_a(self):
        from messaging.models import DigestMessage, DigestSettings
        with tenant_context(self.college_b):
            DigestSettings.objects.update_or_create(pk=1, defaults={'fee_enabled': True, 'fee_dry_run': False})
        self.run_day(DUE + datetime.timedelta(days=1), college=self.college_b)
        with tenant_context(self.college_b):
            self.assertFalse(DigestMessage.objects.exists())
        self.assertEqual(self.sent, [])
        self.run_day(DUE + datetime.timedelta(days=1))
        self.assertEqual({s[0] for s in self.sent}, {'+919000000001'})

    def test_03_off_and_in_dry_run_by_default_and_a_dry_run_sends_nothing_and_makes_no_link(self):
        from fees.models import PayLink
        from messaging.models import DigestSettings
        with self.tenant():
            fresh = DigestSettings()
            self.assertEqual((fresh.fee_enabled, fresh.fee_dry_run), (False, True))
        self.settings(fee_enabled=False)
        self.assertEqual(self.run_day(DUE + datetime.timedelta(days=1)), (None, []))
        self.with_razorpay()
        self.settings(fee_enabled=True, fee_dry_run=True)
        self.run_day(DUE + datetime.timedelta(days=1))
        self.assertEqual(self.sent, [])
        message = self.messages()[0]
        self.assertEqual(message.status, 'dry_run')
        self.assertIn('[payment link]', message.rendered_text)
        with self.tenant():
            self.assertFalse(PayLink.objects.exists())

    def test_04_never_twice_and_separate_from_the_absence_digest(self):
        from messaging import services
        from messaging.models import DigestMessage, DigestRun
        day = DUE + datetime.timedelta(days=1)
        self.run_day(day)
        self.assertEqual(self.run_day(day), (None, []))
        self.assertEqual(len(self.sent), 1)
        with self.tenant():
            absence_run = DigestRun.objects.create(kind='absence', date=day, mode='live')
            DigestMessage.objects.create(run=absence_run, kind='absence', guardian=self.g_sib, digest_date=day, mode='live')
            self.assertEqual(DigestMessage.objects.filter(guardian=self.g_sib, digest_date=day).count(), 2)
            run = DigestRun.objects.get(kind='fee_reminder', date=day)
            self.assertEqual(services.build_fee_messages(run, services.DigestSettings.current(), at(day)), [])  # resumed: nothing new


class WhoAndWhenTests(ReminderWorld):
    def test_05_the_schedule(self):
        from fees.reminders import is_reminder_day
        reminder_days = [offset for offset in range(-10, 40) if is_reminder_day(DUE, DUE + datetime.timedelta(days=offset), 3, 7, 4)]
        self.assertEqual(reminder_days, [-3, 1, 8, 15, 22])
        self.assertEqual([o for o in range(-10, 40) if is_reminder_day(DUE, DUE + datetime.timedelta(days=o), 0, 10, 2)], [1, 11])
        for offset, expected in ((-3, 1), (-2, 0), (0, 0), (1, 1), (2, 0), (29, 0)):
            before = len(self.messages())
            self.run_day(DUE + datetime.timedelta(days=offset))
            self.assertEqual(len(self.messages()) - before, expected, offset)

    def test_06_paid_means_no_reminder_and_part_paid_shows_what_is_left_with_the_fine(self):
        self.pay(self.s1, 42000, day=D(2026, 7, 10))
        self.pay(self.s2, 40000, day=D(2026, 7, 10))
        self.run_day(DUE + datetime.timedelta(days=1))
        text = self.messages()[0].params[1]
        self.assertNotIn(self.stud1.first_name + ' ' + self.stud1.last_name, text)
        self.assertIn('Rs 2,050 due on 15 Jul 2026', text)  # 2,000 left + Rs 50 fine for one day
        self.pay(self.s2, 2050, day=DUE + datetime.timedelta(days=1))
        self.run_day(DUE + datetime.timedelta(days=8))
        self.assertEqual(len(self.messages()), 1)

    def test_07_brothers_and_sisters_in_one_message(self):
        self.run_day(DUE - datetime.timedelta(days=3))
        (message,) = self.messages()
        self.assertEqual(message.guardian_id, self.g_sib.pk)
        self.assertEqual(message.params[1].count('Rs 42,000 due on 15 Jul 2026'), 2)
        self.assertEqual(len(self.sent), 1)

    def test_08_students_without_a_guardian_are_counted(self):
        from main_app.models import StudentGuardian
        with self.tenant():
            StudentGuardian.objects.filter(student=self.s2).delete()
        run, _ = self.run_day(DUE + datetime.timedelta(days=1))
        self.assertEqual(run.unreachable_students, 1)


class ContentTests(ReminderWorld):
    def test_09_each_child_gets_a_working_link_of_their_own_when_online_payment_is_set_up(self):
        from fees.models import PayLink
        self.with_razorpay()
        self.run_day(DUE + datetime.timedelta(days=1))
        text = self.sent[0][3][1]
        self.assertEqual(text.count('/pay/'), 2)
        self.assertEqual(self.sent[0][1], 'fee_reminder_en')
        with self.tenant():
            links = {link.student_id: link for link in PayLink.objects.all()}
        self.assertEqual(set(links), {self.s1.pk, self.s2.pk})
        for link in links.values():
            self.assertIn('/pay/%s/' % link.token, text)
            page = Client(HTTP_HOST=HOST_A).get('/pay/%s/' % link.token)
            self.assertContains(page, 'Rs 42,050')  # what the reminder names: instalment 1 + Rs 50 fine, not instalment 2
        self.assertNotIn('\n', ''.join(self.sent[0][3]))

    def test_09_without_online_payment_there_is_no_link_and_no_mention_of_one(self):
        self.run_day(DUE + datetime.timedelta(days=1))
        self.assertNotIn('/pay/', self.sent[0][3][1])
        self.assertNotIn('[payment link]', self.sent[0][3][1])
        self.assertEqual(self.sent[0][1], 'fee_reminder_office_en')
        self.assertNotIn('link', self.messages()[0].rendered_text)

    def test_09_a_long_list_fits(self):
        from main_app.models import CustomUser, Student, StudentGuardian
        from messaging.digest import MAX_SUMMARY
        with self.tenant():
            for i in range(30):
                user = CustomUser.objects.create_user('kid%d@a.in' % i, 'x', user_type='3', first_name='Kid%d' % i, last_name='Longsurname' * 2)
                student = Student.objects.get(admin=user)
                student.section_id = self.sec1
                student.save()
                StudentGuardian.objects.create(student=student, guardian=self.g_sib, relation='father', is_primary=True)
        self.charge()
        self.run_day(DUE + datetime.timedelta(days=1))
        summary = self.sent[0][3][1]
        self.assertLessEqual(len(summary), MAX_SUMMARY)
        self.assertIn('more', summary)

    def test_10_only_the_approved_template_in_the_guardians_language(self):
        from main_app.models import Guardian
        with self.tenant():
            Guardian.objects.filter(pk=self.g_sib.pk).update(preferred_language='ta')
        self.run_day(DUE + datetime.timedelta(days=1))
        self.assertEqual(self.sent[0][1:3], ('fee_reminder_office_ta', 'ta'))  # no online payment here: the office wording


class PageTests(ReminderWorld):
    def test_11_the_report_and_csv_show_fee_reminders(self):
        day = DUE + datetime.timedelta(days=1)
        self.run_day(day)
        page = self.as_user(self.admin).get('/messaging/report/?date=%s' % day.isoformat())
        self.assertContains(page, 'id="fee-reminders"')
        self.assertContains(page, 'Fee reminder')
        csv = self.as_user(self.admin).get('/messaging/report.csv?date=%s' % day.isoformat()).content.decode().splitlines()
        self.assertTrue(csv[0].endswith(',kind'))
        self.assertTrue(csv[1].endswith(',fee_reminder'))

    def test_12_only_the_college_admin_changes_the_settings_and_it_is_audited(self):
        from audit_trail.models import AuditLog
        for user in (self.accounts, self.principal, self.staff1, self.stud1):
            self.assertEqual(self.as_user(user).post('/messaging/', {'fee_enabled': 'on'}).status_code, 403, user.email)
        response = self.as_user(self.admin).post('/messaging/', {
            'send_time': '17:00', 'default_language': 'en', 'primary_guardian_only': 'on', 'retention_months': '12', 'dry_run': 'on',
            'fee_enabled': 'on', 'fee_dry_run': 'on', 'fee_send_time': '09:15', 'fee_days_before': '5', 'fee_every_days': '10',
            'fee_max_overdue': '2'})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            entry = AuditLog.objects.filter(model_label='messaging.DigestSettings', action='update').latest('id')
        self.assertTrue({'fee_send_time', 'fee_days_before', 'fee_every_days', 'fee_max_overdue', 'fee_dry_run'} <= set(entry.changes))
        self.assertEqual(entry.actor_email, 'admin@a.in')
