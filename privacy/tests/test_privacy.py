"""DPDP notice, requests, copy of data and erasure (docs/DPDP_ACCEPTANCE.md, checks 1-9).

World (fees/tests/base.py on main_app/tests/world.py): stud1 and stud2 in section sec1 (Maths offering sub1), stud3 in sec2;
stud1 has result 11/22, stud2 777/888. Here stud1 has a mother of their own and a father shared with stud2 (siblings),
and a WhatsApp message to each parent.
"""
import datetime
import io
import json

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import Client
from django.utils import timezone
from openpyxl import load_workbook

from colleges.tests.base import HOST_A, HOST_B
from fees.tests.base import FeesWorld

MOTHER_PHONE, FATHER_PHONE = '+919800000001', '+919800000002'


class PrivacyWorld(FeesWorld):
    def setUp(self):
        super().setUp()
        from main_app.models import Guardian, StudentGuardian
        from messaging.models import DigestMessage, DigestRun
        with self.tenant():
            s = self.s1
            s.roll_number, s.date_of_birth = '25CS001', datetime.date(2007, 3, 4)
            s.save()
            u = self.stud1
            u.phone, u.address, u.gender = '+919811111111', '12 Lake Road', 'F'
            u.save()
            self.mother = Guardian.objects.create(full_name='Mala Mother', phone=MOTHER_PHONE, email='mala@x.in', whatsapp_consent='yes')
            self.father = Guardian.objects.create(full_name='Faiz Father', phone=FATHER_PHONE, whatsapp_consent='yes')
            StudentGuardian.objects.create(student=s, guardian=self.mother, relation='mother', is_primary=True)
            StudentGuardian.objects.create(student=s, guardian=self.father, relation='father')
            StudentGuardian.objects.create(student=self.s2, guardian=self.father, relation='father', is_primary=True)
            run = DigestRun.objects.create(date=datetime.date(2026, 1, 5), mode='live', state='done')
            self.msg_mother = DigestMessage.objects.create(run=run, guardian=self.mother, digest_date=run.date, mode='live', status='delivered',
                                                           params=['Mala Mother', '5 Jan 2026', 'Stu (P1)', 'College A'],
                                                           rendered_text='Dear Mala Mother, on 5 Jan 2026 the following were marked absent: Stu (P1).')
            self.msg_father = DigestMessage.objects.create(run=run, guardian=self.father, digest_date=run.date, mode='live', status='read',
                                                           params=['Faiz Father'], rendered_text='Dear Faiz Father, absent: Stu (P1), Stu (P2).')

    def withdraw_all(self, student):
        from academics.models import Enrolment
        with self.tenant():
            for e in Enrolment.objects.filter(student=student):
                e.status, e.withdrawn_on = Enrolment.WITHDRAWN, datetime.date(2026, 5, 1)
                e.save()

    def add_request(self, **fields):
        from privacy.models import DataRequest
        fields.setdefault('student', self.s1)
        fields.setdefault('kind', 'erasure')
        fields.setdefault('requester_name', 'Stu One')
        fields.setdefault('channel', 'email')
        fields.setdefault('request_text', 'Please delete my data')
        with self.tenant():
            return DataRequest.objects.create(**fields)

    def workbook(self, response):
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(b''.join(response.streaming_content) if response.streaming else response.content))

    def sheet_text(self, book):
        return '\n'.join(' | '.join('' if v is None else str(v) for v in row) for ws in book for row in ws.iter_rows(values_only=True))

    def audit(self, **filters):
        from audit_trail.models import AuditLog
        with self.tenant():
            return list(AuditLog.objects.filter(**filters))


class NoticeTests(PrivacyWorld):
    def test_check_1_public_notice_with_the_grievance_officer_linked_from_login(self):
        from privacy.models import PrivacySettings
        with self.tenant():
            PrivacySettings.objects.create(pk=1, officer_name='Dr Priya Officer', officer_email='dpo@a.in', response_days=15)
        page = Client(HTTP_HOST=HOST_A).get('/privacy-notice/')
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        self.assertIn('College A', body)
        self.assertIn('Dr Priya Officer', body)
        self.assertIn('within 15 days', body)
        self.assertIn('Data Protection Board of India', body)
        self.assertNotIn('Dr Priya Officer', Client(HTTP_HOST=HOST_B).get('/privacy-notice/').content.decode())
        self.assertIn('href="/privacy-notice/"', Client(HTTP_HOST=HOST_A).get('/').content.decode())


class RequestTests(PrivacyWorld):
    def test_check_2_admin_records_and_answers_a_request_with_due_dates_and_audit(self):
        from privacy.models import DataRequest, PrivacySettings
        client = self.as_user(self.admin)
        yesterday = timezone.localdate() - datetime.timedelta(days=1)
        r = client.post('/privacy/requests/new/', {'student': self.s1.pk, 'kind': 'correction', 'requester_name': 'Mala Mother',
                                                   'relation': 'parent', 'channel': 'paper', 'received_on': yesterday.isoformat(),
                                                   'request_text': 'Date of birth is wrong'})
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            obj = DataRequest.objects.get()
            self.assertEqual(obj.due_on, yesterday + datetime.timedelta(days=30))  # 30 days by default
            PrivacySettings.objects.create(pk=1, response_days=10)
        late = self.add_request(kind='access', received_on=timezone.localdate() - datetime.timedelta(days=11))
        self.assertEqual(late.due_on, late.received_on + datetime.timedelta(days=10))
        page = client.get('/privacy/').content.decode()
        self.assertIn('id="overdue-count">1 overdue', page)
        self.assertIn('<tr data-request="%d" class="table-danger">' % late.pk, page)
        # a general grievance needs no student; any other kind does
        r = client.post('/privacy/requests/new/', {'kind': 'access', 'requester_name': 'X', 'relation': 'other', 'channel': 'email',
                                                   'received_on': '2026-11-02', 'request_text': 'x'})
        self.assertContains(r, 'Choose the student this request is about.')
        # completing or refusing needs a note
        r = client.post('/privacy/requests/%d/' % obj.pk, {'status': 'refused', 'resolution': ''})
        self.assertContains(r, 'Say what was done')
        r = client.post('/privacy/requests/%d/' % obj.pk, {'status': 'completed', 'resolution': 'Corrected from the 10th mark sheet.'})
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            obj.refresh_from_db()
        self.assertEqual((obj.status, obj.handled_by_id), ('completed', self.admin.pk))
        self.assertIsNotNone(obj.closed_at)
        client.post('/privacy/requests/%d/' % obj.pk, {'status': 'in_progress', 'resolution': 'reopen'})
        with self.tenant():
            obj.refresh_from_db()
        self.assertEqual(obj.status, 'completed')  # closed requests stay closed
        entries = self.audit(model_label='privacy.DataRequest', object_pk=str(obj.pk))
        self.assertGreaterEqual(len(entries), 2)
        self.assertNotIn('Mala Mother', json.dumps([e.changes for e in entries]))  # requester's name is masked
        self.assertNotIn('Date of birth is wrong', json.dumps([e.changes for e in entries]))

    def test_check_3_student_raises_their_own_requests_and_sees_only_theirs(self):
        from privacy.models import DataRequest
        client = self.as_user(self.stud1)
        r = client.post('/privacy/me/', {'kind': 'access', 'request_text': 'Send me my data'})
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            obj = DataRequest.objects.get()
        self.assertEqual((obj.student_id, obj.channel, obj.relation, obj.requester_name), (self.s1.pk, 'portal', 'self', 'Stu One'))
        self.add_request(student=self.s2, kind='grievance', request_text='OTHER STUDENT GRIEVANCE')
        self.assertNotIn('OTHER STUDENT', client.get('/privacy/me/').content.decode())
        for _ in range(4):
            client.post('/privacy/me/', {'kind': 'grievance', 'request_text': 'more'})
        r = client.post('/privacy/me/', {'kind': 'grievance', 'request_text': 'sixth'})
        self.assertContains(r, 'You already have 5 open requests')
        with self.tenant():
            self.assertEqual(DataRequest.objects.filter(student=self.s1).count(), 5)


class ExportTests(PrivacyWorld):
    def test_check_4_export_has_every_sheet_with_only_this_students_data_and_is_audited(self):
        self.charge()
        self.pay(self.s1, 1000)
        book = self.workbook(self.as_user(self.admin).get('/privacy/students/%d/export/' % self.s1.pk))
        self.assertEqual(book.sheetnames, ['About', 'Profile', 'Parents', 'Consent', 'Classes', 'Attendance', 'Marks', 'Fees',
                                           'Receipts', 'WhatsApp messages', 'Privacy requests', 'Who opened your record'])
        text = self.sheet_text(book)
        for expected in ('stud1@a.in', '25CS001', '2007-03-04', '12 Lake Road', 'Mala Mother', 'Faiz Father', 'MA101', '11 | 22',
                         'Present', 'Dear Mala Mother', 'Razorpay', 'Payment | Tuition | -1000'):
            self.assertIn(expected, text)
        for leaked in ('777', '888', 'stud2@a.in', 'Stu, Two'):
            self.assertNotIn(leaked, text)
        self.assertEqual(len(self.audit(action='export', model_label='privacy.StudentData')), 1)

    def test_check_4_student_downloads_only_their_own(self):
        client = self.as_user(self.stud2)
        text = self.sheet_text(self.workbook(client.get('/privacy/me/export/')))
        self.assertIn('stud2@a.in', text)
        self.assertNotIn('stud1@a.in', text)
        self.assertNotIn('Dear Mala Mother', text)
        self.assertEqual(client.get('/privacy/students/%d/export/' % self.s1.pk).status_code, 403)
        self.assertEqual(len(self.audit(action='export', model_label='privacy.StudentData')), 1)


class ErasureTests(PrivacyWorld):
    def erase(self, word='25CS001', request=None, user=None):
        data = {'confirm': word}
        if request:
            data['request'] = request.pk
        return self.as_user(user or self.admin).post('/privacy/students/%d/erase/' % self.s1.pk, data)

    def test_check_5_7_9_erasure_anonymises_keeps_records_and_closes_the_request(self):
        from main_app.models import (
            AttendanceReport,
            ConsentRecord,
            CustomUser,
            Guardian,
            StudentGuardian,
            StudentResult,
        )
        from messaging.models import DigestMessage
        from privacy.models import DataRequest, Erasure
        with self.tenant():
            ConsentRecord.objects.create(guardian=self.mother, value='yes', method='paper_form')
            self.stud1.profile_pic.save('face.png', ContentFile(b'\x89PNG fake'), save=True)
            photo = self.stud1.profile_pic.name
            self.assertTrue(default_storage.exists(photo))
        self.withdraw_all(self.s1)
        req = self.add_request()
        r = self.erase(request=req)
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            user = CustomUser.objects.get(pk=self.stud1.pk)
            self.assertEqual((user.first_name, user.last_name, user.email, user.phone, user.address, user.gender, user.profile_pic.name),
                             ('Erased', 'student #%d' % self.s1.pk, 'erased-%d@erased.invalid' % user.pk, '', '', '', ''))
            self.assertFalse(user.is_active)
            self.assertFalse(user.has_usable_password())
            self.assertFalse(default_storage.exists(photo))
            s = user.student
            self.assertEqual((s.roll_number, s.date_of_birth, s.section_id), (None, None, self.sec1))
            # kept: attendance, marks, consent evidence
            self.assertEqual(AttendanceReport.objects.filter(student=s).count(), 1)
            self.assertEqual(StudentResult.objects.get(student=s).test, 11)
            self.assertEqual(ConsentRecord.objects.filter(guardian=self.mother).count(), 1)
            # P9: the mother (only this student's) is anonymised and her message text cleared; the shared father is only unlinked
            mother = Guardian.objects.get(pk=self.mother.pk)
            self.assertEqual((mother.full_name, mother.email, mother.whatsapp_consent), ('Erased parent', '', 'no'))
            self.assertNotEqual(mother.phone, MOTHER_PHONE)
            m = DigestMessage.objects.get(pk=self.msg_mother.pk)
            self.assertEqual((m.rendered_text, m.params, m.status), ('', [], 'delivered'))
            father = Guardian.objects.get(pk=self.father.pk)
            self.assertEqual((father.full_name, father.phone), ('Faiz Father', FATHER_PHONE))
            self.assertFalse(StudentGuardian.objects.filter(student=s, guardian=father).exists())
            self.assertTrue(StudentGuardian.objects.filter(student=self.s2, guardian=father).exists())
            self.assertIn('Stu (P2)', DigestMessage.objects.get(pk=self.msg_father.pk).rendered_text)
            req = DataRequest.objects.get(pk=req.pk)
            self.assertEqual((req.status, req.requester_name, req.request_text), ('completed', '(erased)', '(erased)'))
            self.assertIn('Personal data erased', req.resolution)
            self.assertEqual(Erasure.objects.get(student=s).summary, {'parents_anonymised': 1, 'parents_unlinked': 1, 'messages_cleared': 1})
        # the student can no longer log in
        login = Client(HTTP_HOST=HOST_A).post('/doLogin/', {'email': 'stud1@a.in', 'password': 'x'})
        self.assertNotEqual(login.get('Location'), '/student/home/')
        # check 9: the audit log says personal fields changed, never their old values
        changes = json.dumps([e.changes for e in self.audit()])
        for old in ('stud1@a.in', '25CS001', '12 Lake Road', 'Mala Mother', '+919811111111', MOTHER_PHONE):
            self.assertNotIn(old, changes)
        self.assertIn('[personal data]', changes)

    def snapshot_s1(self):
        from main_app.models import CustomUser, StudentGuardian
        with self.tenant():
            u = CustomUser.objects.get(pk=self.stud1.pk)
            return (u.first_name, u.email, u.is_active, u.student.roll_number, StudentGuardian.objects.filter(student_id=self.s1.pk).count())

    def test_check_6_refused_while_enrolled_owing_unconfirmed_or_already_done(self):
        before = self.snapshot_s1()
        r = self.erase()
        self.assertContains(r, 'Still enrolled in 1 class')
        self.assertEqual(self.snapshot_s1(), before)
        self.withdraw_all(self.s1)
        self.charge()
        r = self.erase()
        self.assertContains(r, 'Owes Rs')
        self.assertEqual(self.snapshot_s1(), before)

    def test_check_6_wrong_confirmation_and_second_erasure(self):
        self.withdraw_all(self.s1)
        before = self.snapshot_s1()
        r = self.erase(word='25CS002')
        self.assertContains(r, 'That does not match. Nothing was erased.')
        self.assertEqual(self.snapshot_s1(), before)
        self.assertEqual(self.erase().status_code, 302)
        self.assertContains(self.as_user(self.admin).get('/privacy/students/%d/erase/' % self.s1.pk), 'already been erased')

    def test_check_6_a_pending_cheque_blocks_erasure(self):
        self.withdraw_all(self.s1)
        self.charge()
        self.pay(self.s1, 84000, mode='cheque')  # pays everything, but the cheque has not cleared
        self.assertContains(self.erase(), 'cheque or demand draft not yet cleared')


class AccessTests(PrivacyWorld):
    ADMIN_PAGES = ['/privacy/', '/privacy/settings/', '/privacy/requests/new/', '/privacy/requests/{req}/',
                   '/privacy/students/{s1}/export/', '/privacy/students/{s1}/erase/']

    def test_check_8_only_the_college_admin_and_the_student_themself(self):
        req = self.add_request()
        pages = [p.format(req=req.pk, s1=self.s1.pk) for p in self.ADMIN_PAGES]
        for user in (self.staff1, self.principal, self.accounts, self.stud1):
            client = self.as_user(user)
            for page in pages:
                self.assertEqual(client.get(page).status_code, 403, (user.email, page))
            self.assertEqual(client.post(pages[-1], {'confirm': '25CS001'}).status_code, 403)
        for user in (self.staff1, self.principal, self.accounts, self.admin):
            client = self.as_user(user)
            self.assertEqual(client.get('/privacy/me/').status_code, 403, user.email)
            self.assertEqual(client.get('/privacy/me/export/').status_code, 403, user.email)
        for page in pages:
            self.assertEqual(self.as_user(self.admin).get(page).status_code, 200, page)

    def test_check_8_college_b_never_sees_college_a(self):
        req = self.add_request()
        admin_b = self.make_user(self.college_b, 'admin@b.in', '1', 'Bea', 'Admin')
        client = self.client_for(self.college_b, admin_b)
        self.assertEqual(client.get('/privacy/requests/%d/' % req.pk).status_code, 404)
        self.assertEqual(client.get('/privacy/students/%d/export/' % self.s1.pk).status_code, 404)
        self.assertNotIn('Please delete my data', client.get('/privacy/').content.decode())
