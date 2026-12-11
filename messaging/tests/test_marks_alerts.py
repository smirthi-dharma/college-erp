"""Checks 1-10 of docs/MARKS_ALERTS_ACCEPTANCE.md: WhatsApp marks alerts.

World (main_app/tests/world.py): sub1 = Maths (MA101) for stud1 and stud2, sub2 = Physics (PH101) for stud3. Here g_sib is the
consenting primary guardian of stud1 and stud2, g_three of stud3. "Internal 1" of Maths has Q1 and Q2, 10 marks each:
stud1 6 and 7.5 (13.5 / 20), stud2 absent for both. It is locked on DAY at 11:00; the alerts run at 18:30.
WhatsApp is replaced by a recorder; no test touches the network.
"""
import datetime
import os
from decimal import Decimal as Dec
from unittest import mock

from cryptography.fernet import Fernet
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from main_app import whatsapp
from main_app.tests.world import WorldTestCase

DAY = datetime.date(2026, 3, 10)
KEY = Fernet.generate_key().decode()


def at(day, hour=18, minute=30):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))


def later(days):
    return DAY + datetime.timedelta(days=days)


@override_settings(FIELD_ENCRYPTION_KEYS=[KEY], FIELD_ENCRYPTION_KEY='')
class MarksWorld(WorldTestCase):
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
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        with self.tenant():
            self.g_sib = Guardian.objects.create(full_name='Mr Sib', phone='+919000000001', whatsapp_consent='yes')
            self.g_three = Guardian.objects.create(full_name='Mrs Three', phone='+919000000003', whatsapp_consent='yes')
            for student, guardian in ((self.stud1, self.g_sib), (self.stud2, self.g_sib), (self.stud3, self.g_three)):
                StudentGuardian.objects.create(student=student.student, guardian=guardian, relation='father', is_primary=True)
            DigestSettings.objects.update_or_create(pk=1, defaults={'marks_enabled': True, 'marks_dry_run': False})
        self.s1, self.s2, self.s3 = (self.stud_ids[e] for e in ('stud1@a.in', 'stud2@a.in', 'stud3@a.in'))
        self.internal1, (self.q1, self.q2) = self.assessment(self.sub1, 'Internal 1', {self.s1: (6, '7.5'), self.s2: ('AB', 'AB')})

    def tenant(self):
        return tenant_context(self.college_a)

    def fake_transport(self, phone, name, language, params, credentials):
        self.sent.append((phone, name, language, list(params)))
        return whatsapp.Sent(wamid='wamid.marks.%d' % len(self.sent), category='utility')

    def assessment(self, offering, name, marks, locked_on=DAY, questions=(10, 10)):
        """marks: {student id: (Q1, Q2, ...)} with numbers, 'AB' for absent or None for nothing entered."""
        from obe.models import Assessment, Mark, Question
        with self.tenant():
            a = Assessment.objects.create(offering_id=offering, name=name)
            qs = [Question.objects.create(assessment=a, label='Q%d' % (i + 1), max_marks=m, order=i) for i, m in enumerate(questions)]
            for student, values in marks.items():
                for q, value in zip(qs, values, strict=True):
                    if value is not None:
                        Mark.objects.create(question=q, student_id=student, absent=value == 'AB',
                                            marks=None if value == 'AB' else Dec(str(value)))
            if locked_on:
                self.lock(a, locked_on)
            return a.pk, [q.pk for q in qs]

    def lock(self, assessment, day, hour=11):
        from obe.models import Assessment
        with self.tenant():
            a = Assessment.objects.get(pk=getattr(assessment, 'pk', assessment))
            a.status, a.locked_at = Assessment.LOCKED, at(day, hour, 0)
            a.save()

    def run_day(self, day, send=True, college=None):
        from messaging import services
        with tenant_context(college or self.college_a):
            run, ids = services.start_run(now=at(day), kind=services.MARKS)
            if send:
                for message_id in ids:
                    services.send_message(message_id)
        return run, ids

    def messages(self, **filters):
        from messaging.models import DigestMessage
        with self.tenant():
            return list(DigestMessage.objects.filter(kind='marks_alert', **filters).order_by('pk'))

    def settings(self, **values):
        from messaging.models import DigestSettings
        with self.tenant():
            DigestSettings.objects.filter(pk=1).update(**values)

    def consent(self, guardian, value):
        from main_app.models import Guardian
        with self.tenant():
            Guardian.objects.filter(pk=guardian.pk).update(whatsapp_consent=value)


class SafetyTests(MarksWorld):
    def test_01_no_consent_no_message_and_they_are_told_once_they_say_yes(self):
        from messaging import services
        self.consent(self.g_sib, 'no')
        self.run_day(DAY)
        self.assertEqual(self.sent, [])
        self.assertEqual([m.status for m in self.messages()], ['skipped_no_consent'])
        self.consent(self.g_sib, 'yes')  # within the 3 days: the marks were never told, so they go now (M8)
        _, ids = self.run_day(later(1), send=False)
        self.assertEqual(len(ids), 1)
        self.consent(self.g_sib, 'no')  # withdrawn after the list was built
        with self.tenant():
            services.send_message(ids[0])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.messages(digest_date=later(1))[0].status, 'skipped_no_consent')

    def test_02_college_b_never_reads_or_messages_college_a(self):
        from messaging.models import DigestMessage, DigestSettings
        with tenant_context(self.college_b):
            DigestSettings.objects.update_or_create(pk=1, defaults={'marks_enabled': True, 'marks_dry_run': False})
        self.run_day(DAY, college=self.college_b)
        with tenant_context(self.college_b):
            self.assertFalse(DigestMessage.objects.exists())
        self.assertEqual(self.sent, [])
        self.run_day(DAY)
        self.assertEqual({s[0] for s in self.sent}, {'+919000000001'})

    def test_03_off_and_dry_run_by_default_and_a_dry_run_does_not_count_as_told(self):
        from messaging.models import DigestSettings
        with self.tenant():
            fresh = DigestSettings()
        self.assertEqual((fresh.marks_enabled, fresh.marks_dry_run), (False, True))
        self.settings(marks_enabled=False)
        self.assertEqual(self.run_day(DAY), (None, []))
        self.settings(marks_enabled=True, marks_dry_run=True)
        self.run_day(DAY)
        self.assertEqual(self.sent, [])
        self.assertEqual([m.status for m in self.messages()], ['dry_run'])
        self.assertIn('13.5 / 20', self.messages()[0].rendered_text)
        self.run_day(later(1))
        self.assertEqual(len(self.messages()), 1)  # the dry-run report does not repeat itself
        self.settings(marks_dry_run=False)
        self.run_day(later(1))
        self.assertEqual(len(self.sent), 1)  # the live run still tells the parent

    def test_04_never_twice_the_same_day_and_never_again_the_next_day(self):
        self.run_day(DAY)
        self.assertEqual(self.run_day(DAY), (None, []))
        self.run_day(later(1))
        self.run_day(later(2))
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.messages()), 1)

    def test_05_open_assessments_and_marks_locked_long_ago_are_never_sent(self):
        self.assessment(self.sub1, 'Open quiz', {self.s1: (5, 5)}, locked_on=None)
        self.assessment(self.sub1, 'Old test', {self.s1: (1, 1)}, locked_on=later(-4))
        self.assessment(self.sub1, 'Recent test', {self.s1: (2, 2)}, locked_on=later(-3))
        self.run_day(DAY)
        text = self.sent[0][3][1]
        self.assertIn('Recent test 4 / 20', text)
        self.assertNotIn('Open quiz', text)
        self.assertNotIn('Old test', text)
        self.settings(marks_lookback_days=5)
        self.run_day(later(1))
        self.assertIn('Old test 2 / 20', self.sent[1][3][1])


class ContentTests(MarksWorld):
    def test_06_golden_example(self):
        self.assessment(self.sub2, 'Quiz 1', {self.s3: (None, None)})  # nothing entered for stud3: nothing to say
        self.run_day(DAY)
        self.assertEqual(self.sent, [('+919000000001', 'marks_alert_en', 'en', [
            'Mr Sib', 'Stu One: Maths (MA101) Internal 1 13.5 / 20; Stu Two: Maths (MA101) Internal 1 absent', 'College A'])])
        self.assertEqual(self.messages()[0].rendered_text, 'Dear Mr Sib, new internal marks: Stu One: Maths (MA101) Internal 1 13.5 / 20; '
                                                           'Stu Two: Maths (MA101) Internal 1 absent. For any query please contact the college. - College A')

    def test_07_one_message_per_guardian_in_their_language_that_fits(self):
        from main_app.models import Guardian
        self.assessment(self.sub1, 'Assignment 1', {self.s1: (10, 9)})
        self.run_day(DAY)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('Stu One: Maths (MA101) Internal 1 13.5 / 20, Maths (MA101) Assignment 1 19 / 20; Stu Two', self.sent[0][3][1])
        with self.tenant():
            Guardian.objects.filter(pk=self.g_three.pk).update(preferred_language='ta')
        for n in range(40):
            self.assessment(self.sub2, 'Weekly quiz number %d with a long name\nand a line break' % n, {self.s3: (n % 10, 1)})
        self.run_day(DAY + datetime.timedelta(days=1))
        phone, name, language, params = self.sent[-1]
        self.assertEqual((phone, name, language), ('+919000000003', 'marks_alert_ta', 'ta'))
        self.assertTrue(all('\n' not in p and len(p) <= 1024 for p in params))
        self.assertIn('மேலும்', params[1])  # the Tamil "and N more"


class CorrectionTests(MarksWorld):
    def test_08_a_corrected_mark_is_sent_once_and_relocking_without_change_sends_nothing(self):
        from obe import services as obe
        from obe.models import Assessment, Mark, MarkChange
        self.run_day(DAY)
        with self.tenant():  # weeks later, long after the lock: the correction itself makes it due again
            a = Assessment.objects.get(pk=self.internal1)
            obe.save_marks(a, {(self.s1, self.q2): (Dec('9.5'), False)}, self.admin, reason='Re-totalled Q2')
            MarkChange.objects.filter(assessment=a).update(changed_at=at(later(20), 9))
        self.run_day(later(20))
        self.assertEqual(self.sent[-1][3][1], 'Stu One: Maths (MA101) Internal 1 15.5 / 20 (corrected)')
        self.run_day(later(21))
        self.assertEqual(len(self.sent), 2)
        with self.tenant():  # unlocked again: whatever the teacher types now is not final, so nothing is sent
            obe.unlock(Assessment.objects.get(pk=self.internal1))
            Mark.objects.filter(question_id=self.q1, student_id=self.s1).update(marks=Dec('2'))
        self.run_day(later(22))
        self.assertEqual(len(self.sent), 2)
        with self.tenant():
            Mark.objects.filter(question_id=self.q1, student_id=self.s1).update(marks=Dec('6'))
        self.lock(self.internal1, later(23))  # locked again with the same total: nothing new to tell
        self.run_day(later(23))
        self.assertEqual(len(self.sent), 2)

    def test_inactive_students_are_left_out(self):
        with self.tenant():
            self.stud2.is_active = False
            self.stud2.save()
        self.run_day(DAY)
        self.assertEqual(self.sent[0][3][1], 'Stu One: Maths (MA101) Internal 1 13.5 / 20')


class PageTests(MarksWorld):
    def test_09_the_report_csv_and_unreachable_students(self):
        no_guardian = self.make_user(self.college_a, 'orphan@a.in', '3', 'No', 'Guardian')
        with self.tenant():
            no_guardian.student.section_id = self.sec1
            no_guardian.student.save()
            orphan = no_guardian.student.pk
        self.assessment(self.sub1, 'Quiz 2', {orphan: (3, 3)})
        self.run_day(DAY)
        page = self.as_user(self.admin).get('/messaging/report/?date=%s' % DAY.isoformat())
        self.assertContains(page, 'id="marks-alerts"')
        self.assertContains(page, '1 student(s) with new marks had no guardian to tell')
        self.assertContains(page, 'Marks alert')
        csv = self.as_user(self.admin).get('/messaging/report.csv?date=%s' % DAY.isoformat()).content.decode().splitlines()
        self.assertTrue(csv[1].endswith(',marks_alert'))

    def test_09_retention_takes_the_notices_with_the_messages(self):
        from messaging import retention
        from messaging.models import MarksNotice
        self.run_day(DAY)
        with self.tenant():
            self.assertEqual(MarksNotice.objects.count(), 2)
            retention.purge(now=at(later(400)))
            self.assertEqual(MarksNotice.objects.count(), 0)

    def test_dpdp_erasure_removes_what_parents_were_told_about_the_childs_marks(self):
        from messaging.models import MarksNotice
        from privacy import services as privacy
        self.run_day(DAY)
        with self.tenant():
            from academics import services as academics
            from academics.models import Enrolment
            for enrolment in Enrolment.objects.filter(student=self.stud2.student):
                academics.withdraw(enrolment)
            privacy.erase(self.stud2.student, self.admin)
            self.assertEqual(list(MarksNotice.objects.values_list('student_id', flat=True)), [self.s1])

    def test_10_only_the_college_admin_changes_the_settings_and_it_is_audited(self):
        from audit_trail.models import AuditLog
        for user in (self.accounts, self.principal, self.staff1, self.stud1):
            self.assertEqual(self.as_user(user).post('/messaging/', {'marks_enabled': 'on'}).status_code, 403, user.email)
        response = self.as_user(self.admin).post('/messaging/', {
            'send_time': '17:00', 'default_language': 'en', 'primary_guardian_only': 'on', 'retention_months': '12', 'dry_run': 'on',
            'fee_dry_run': 'on', 'marks_enabled': 'on', 'marks_dry_run': 'on', 'marks_send_time': '19:15', 'marks_lookback_days': '5'})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            entry = AuditLog.objects.filter(model_label='messaging.DigestSettings', action='update').latest('id')
        self.assertEqual(set(entry.changes), {'marks_send_time', 'marks_lookback_days', 'marks_dry_run'})
        self.assertEqual(entry.actor_email, 'admin@a.in')
        self.assertContains(self.as_user(self.admin).get('/messaging/'), 'Marks alerts are on in <strong>dry run</strong>')
