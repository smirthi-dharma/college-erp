"""Login invitations and the student cap (docs/INVITATIONS_ACCEPTANCE.md, checks 1-7; check 8 is in
colleges/tests/test_onboarding.py). World: main_app/tests/world.py (stud1, stud2 in section sec1; stud3 in sec2)."""
import datetime
import re
from unittest import mock

from django.core import mail
from django.db import connection
from django.test import Client
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context, tenant_context

from bulk_import.tests.helpers import ImportTestBase, student_row
from colleges.tests.base import HOST_A, HOST_B

LINK = re.compile(r'(http://a\.testserver/set-password/[^\s]+/)')


class InviteWorld(ImportTestBase):
    def setUp(self):
        super().setUp()
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.teacher = self.no_password(self.make_user(self.college_a, 'newteacher@a.in', '2', 'Nila', 'Teacher'))
        for user in (self.stud1, self.stud2, self.stud3):
            self.no_password(user)
        self.gone = self.make_user(self.college_a, 'gone@a.in', '3', 'Gone', 'Student')
        with self.tenant():
            self.gone.student.section_id = self.sec1
            self.gone.student.save()
            self.gone.is_active = False
            self.gone.save()
        self.no_password(self.gone)
        self.with_password = self.make_user(self.college_a, 'haspw@a.in', '3', 'Has', 'Password')
        with self.tenant():
            self.with_password.student.section_id = self.sec1
            self.with_password.student.save()

    def tenant(self):
        return tenant_context(self.college_a)

    def no_password(self, user):
        with self.tenant():
            user.set_unusable_password()
            user.save()
        return user

    def send(self, client=None, follow=False, **data):
        return (client or self.client_admin).post('/invitations/send/', data, follow=follow)

    def recipients(self):
        return sorted(address for message in mail.outbox for address in message.to)

    def sent_rows(self, user=None):
        from invitations.models import Invitation
        with self.tenant():
            qs = Invitation.objects.all()
            return list(qs.filter(user=user) if user else qs)

    def set_cap(self, cap):
        college = self.college_a
        with schema_context(get_public_schema_name()):
            college.student_cap = cap
            college.save(update_fields=['student_cap'])
        self.addCleanup(setattr, college, 'student_cap', None)


class InvitationTests(InviteWorld):
    def test_check_1_an_imported_teacher_sets_a_password_through_the_invitation_and_logs_in(self):
        r = self.send(group='staff')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.recipients(), ['newteacher@a.in'])  # staff1/staff2 already have passwords
        message = mail.outbox[0]
        self.assertIn('College A', message.from_email)
        self.assertIn('newteacher@a.in', message.body)
        link = LINK.search(message.body).group(1)  # check 6: the link is on this college's own address
        visitor = Client(HTTP_HOST=HOST_A)
        path = link.split('testserver', 1)[1]
        self.assertEqual(visitor.get(path).status_code, 200)
        r = visitor.post(path, {'new_password1': 'Kalam-Rocket-1931', 'new_password2': 'Kalam-Rocket-1931'})
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            self.teacher.refresh_from_db()
            self.assertTrue(self.teacher.check_password('Kalam-Rocket-1931'))
        self.assertEqual(visitor.get(path).status_code, 400)  # works once
        login = Client(HTTP_HOST=HOST_A).post('/doLogin/', {'email': 'newteacher@a.in', 'password': 'Kalam-Rocket-1931'})
        self.assertEqual(login.status_code, 302)
        self.assertIn('/staff/', login['Location'])
        from audit_trail.models import AuditLog
        with self.tenant():
            entry = AuditLog.objects.get(model_label='invitations.Invitation')
        self.assertEqual((entry.actor_email, entry.changes), ('admin@a.in', {'people': [None, 1]}))
        self.assertNotIn('set-password', str(entry.changes) + entry.object_repr)  # no link or token kept

    def test_check_2_one_section_only_active_people_without_a_password(self):
        self.send(group='students', section=self.sec1)
        self.assertEqual(self.recipients(), ['stud1@a.in', 'stud2@a.in'])

    def test_check_3_no_repeat_within_24_hours_never_more_than_5(self):
        from invitations.models import Invitation
        self.send(group='students', section=self.sec1)
        self.send(group='students', section=self.sec1)
        self.assertEqual(len(mail.outbox), 2)
        r = self.client_admin.post('/invitations/%d/send/' % self.stud1.pk, follow=True)
        self.assertContains(r, 'in the last 24 hours')
        self.assertEqual(len(mail.outbox), 2)
        with self.tenant():  # move the history back a day: allowed again until the fifth
            old = timezone.now() - datetime.timedelta(days=2)
            for row in Invitation.objects.all():
                Invitation.objects.filter(pk=row.pk).delete()
            for user in (self.stud1, self.stud2):
                for _ in range(4 if user == self.stud1 else 5):
                    Invitation.objects.create(user=user, sent_by_email='admin@a.in', status='sent', sent_at=old)
            Invitation.objects.create(user=self.stud1, sent_by_email='admin@a.in', status='failed', sent_at=old, error='x')  # 4 sent + 1 failed
            Invitation.objects.create(user=self.stud3, sent_by_email='admin@a.in', status='failed', sent_at=timezone.now(), error='x')
        mail.outbox.clear()
        self.client_admin.post('/invitations/%d/send/' % self.stud2.pk)  # fifth already sent
        self.send(group='students')
        self.assertEqual(self.recipients(), ['stud1@a.in', 'stud3@a.in'])  # a failed attempt does not count

    def test_check_4_a_failed_email_is_recorded_and_the_rest_still_go(self):
        from django.core.mail import EmailMessage
        real_send = EmailMessage.send

        def flaky(message, *args, **kwargs):
            if 'stud1@a.in' in message.to:
                raise OSError('SMTP connection refused')
            return real_send(message, *args, **kwargs)
        with mock.patch.object(EmailMessage, 'send', flaky):
            self.send(group='students', section=self.sec1)
        self.assertEqual(self.recipients(), ['stud2@a.in'])
        failed = self.sent_rows(self.stud1)
        self.assertEqual([(r.status, r.error) for r in failed], [('failed', 'SMTP connection refused')])
        self.send(group='students', section=self.sec1)  # a failure does not block a retry
        self.assertEqual(self.recipients(), ['stud1@a.in', 'stud2@a.in'])

    def test_check_5_forgot_password_works_for_a_never_set_account_not_for_a_switched_off_one(self):
        visitor = Client(HTTP_HOST=HOST_A)
        visitor.post('/accounts/password_reset/', {'email': 'NewTeacher@a.in'})
        self.assertEqual(self.recipients(), ['newteacher@a.in'])
        self.assertIn('http://a.testserver/accounts/reset/', mail.outbox[0].body)
        visitor.post('/accounts/password_reset/', {'email': 'gone@a.in'})
        self.assertEqual(len(mail.outbox), 1)

    def test_check_6_only_the_college_admin_and_never_across_colleges(self):
        for user in (self.staff1, self.principal, self.accounts, self.stud1):
            client = self.as_user(user)
            self.assertEqual(client.get('/invitations/').status_code, 403, user.email)
            self.assertEqual(self.send(client, group='students').status_code, 403, user.email)
            self.assertEqual(client.post('/invitations/%d/send/' % self.teacher.pk).status_code, 403, user.email)
        self.assertEqual(self.client_admin.get('/invitations/').status_code, 200)
        admin_b = self.make_user(self.college_b, 'admin@b.in', '1', 'Bea', 'Admin')
        client_b = self.client_for(self.college_b, admin_b)
        client_b.post('/invitations/%d/send/' % self.teacher.pk)
        client_b.post('/invitations/send/', {'group': 'students'})
        self.assertEqual(mail.outbox, [])
        self.assertNotIn('newteacher@a.in', client_b.get('/invitations/').content.decode())
        connection.set_schema_to_public()
        self.assertTrue(HOST_B)

    def test_when_the_background_worker_is_down_small_batches_go_at_once_and_big_ones_are_refused_cleanly(self):
        from audit_trail.models import AuditLog
        from invitations import services, tasks
        with mock.patch.object(tasks.send_invitations, 'delay', side_effect=OSError('Error 61 connecting to localhost:6379')):
            r = self.send(group='students', section=self.sec1)
            self.assertEqual(r.status_code, 302)
            self.assertEqual(self.recipients(), ['stud1@a.in', 'stud2@a.in'])
            with mock.patch.object(services, 'INLINE_MAX', 0):  # only stud3 is still to invite: 1 > 0
                r = self.send(group='students', follow=True)
        self.assertContains(r, 'The background sender is not running, so nothing was sent.')
        self.assertEqual(len(mail.outbox), 2)  # stud3 was not sent
        with self.tenant():
            self.assertEqual(AuditLog.objects.filter(model_label='invitations.Invitation').count(), 1)

    def test_the_page_lists_who_is_waiting(self):
        self.send(group='staff')
        page = self.client_admin.get('/invitations/').content.decode()
        self.assertIn('data-user="%d"' % self.teacher.pk, page)
        self.assertIn('data-user="%d"' % self.stud1.pk, page)
        self.assertNotIn('data-user="%d"' % self.gone.pk, page)
        self.assertNotIn('data-user="%d"' % self.with_password.pk, page)
        self.assertIn('never invited', page)
        self.assertRegex(page, re.compile(r'data-user="%d">.*?<td>1, last ' % self.teacher.pk, re.S))


class StudentCapTests(InviteWorld):
    def test_check_7_import_and_add_student_stop_at_the_cap_and_updates_still_work(self):
        # active students: stud1, stud2, stud3, haspw (gone is switched off and does not count)
        self.set_cap(4)
        r = self.students([student_row(1)])
        problems = self.problems(r)
        self.assertEqual(len(problems), 1)
        self.assertIn('allows 4 active students and you have 4', problems[0][2])
        with self.tenant():
            self.stud1.student.roll_number = '21CS001'
            self.stud1.student.save()
        r = self.students([student_row(1, email='stud1@a.in', first_name='Stu', last_name='One')], update=True)
        self.assertTrue(r.context['plan'].ok, r.context['plan'].problems)  # an update adds nobody
        r = self.client_admin.post('/student/add/', {}, follow=True)
        self.assertContains(r, 'allows 4 active students')
        self.set_cap(5)
        r = self.students([student_row(9)])
        self.assertTrue(r.context['plan'].ok, r.context['plan'].problems)
        r = self.students([student_row(9), student_row(10)])
        self.assertIn('2 new students cannot be added', self.problems(r)[0][2])

    def test_the_setup_checklist_shows_the_count_and_warns_from_90_percent(self):
        self.set_cap(40)
        page = self.client_admin.get('/setup/').content.decode()
        self.assertIn('Active students: <strong>4</strong> of 40', page)
        self.assertNotIn('nearly full', page)
        self.set_cap(4)
        self.assertIn('nearly full', self.client_admin.get('/setup/').content.decode())
