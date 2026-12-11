"""Checks 1-10 of docs/CERTIFICATES_ACCEPTANCE.md: bonafide and transfer certificates.

World (main_app/tests/world.py): Stu One (male, roll 21CS001) in sec1 of programme C1 (8 semesters, batch 2025), taking
Maths; his primary parent is Mr Sib (father). The golden day is 11 Dec 2026, academic year 2026-27.
"""
import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from django_tenants.utils import tenant_context

from colleges.tests.base import HOST_B
from main_app.tests.world import WorldTestCase

DAY = datetime.date(2026, 12, 11)
GOLDEN = ('This is to certify that Stu One (roll no. 21CS001), son of Mr Sib, is a bonafide student of this college, studying in '
          'the 2nd year of C1 (batch 2025) during the academic year 2026-27. This certificate is issued on request for the '
          'purpose of bank loan.')


class CertWorld(WorldTestCase):
    def setUp(self):
        super().setUp()
        from main_app.models import CustomUser, Guardian, Student, StudentGuardian
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        with self.tenant():
            CustomUser.objects.filter(pk=self.stud1.pk).update(gender='M')
            CustomUser.objects.filter(pk=self.stud2.pk).update(gender='F')
            Student.objects.filter(pk=self.stud1.student.pk).update(roll_number='21CS001')
            sib = Guardian.objects.create(full_name='Mr Sib', phone='+919000000001')
            StudentGuardian.objects.create(student=self.stud1.student, guardian=sib, relation='father', is_primary=True)
        self.s1 = self.stud_ids['stud1@a.in']

    def tenant(self):
        return tenant_context(self.college_a)

    def student(self, pk=None):
        from main_app.models import Student
        return Student.objects.get(pk=pk or self.s1)

    def bonafide(self, purpose='bank loan', day=DAY, pk=None):
        from certificates import services
        with self.tenant():
            return services.issue_bonafide(self.student(pk), purpose, self.admin, day=day)

    def tc(self, day=DAY, **kwargs):
        from certificates import services
        kwargs.setdefault('reason', 'Transfer to another institution')
        with self.tenant():
            return services.issue_tc(self.student(), self.admin, datetime.date(2026, 12, 1), day=day, **kwargs)


class IssueTests(CertWorld):
    def test_01_golden_bonafide(self):
        certificate = self.bonafide()
        self.assertEqual(certificate.display_number, 'BC/2026-27/0001')
        self.assertEqual(certificate.text, GOLDEN)
        page = self.as_user(self.admin).get('/certificates/%d/' % certificate.pk)
        self.assertContains(page, GOLDEN)
        self.assertContains(page, 'BONAFIDE CERTIFICATE')
        self.assertContains(page, certificate.code)
        with self.tenant():  # a daughter, no parent recorded: no relation clause
            text = self.bonafide('scholarship', pk=self.stud_ids['stud2@a.in']).text
        self.assertTrue(text.startswith('This is to certify that Stu Two is a bonafide student'), text)

    def test_01_year_of_study_never_passes_the_programme(self):
        from certificates import services
        june = self.bonafide(day=datetime.date(2026, 6, 30))
        self.assertIn('the 1st year', june.text)
        self.assertIn('academic year 2025-26', june.text)
        self.assertEqual(june.display_number, 'BC/2025-26/0001')
        self.assertIn('the 4th year', self.bonafide(day=datetime.date(2031, 1, 5)).text)
        self.assertEqual([services.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22)],
                         ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd'])

    def test_01_daughter_of_and_no_clause_without_a_gender(self):
        from main_app.models import CustomUser, Guardian, StudentGuardian
        s2 = self.stud_ids['stud2@a.in']
        with self.tenant():
            mother = Guardian.objects.create(full_name='Mrs Two', phone='+919000000002')
            StudentGuardian.objects.create(student_id=s2, guardian=mother, relation='mother', is_primary=True)
        self.assertIn('Stu Two, daughter of Mrs Two, is a bonafide', self.bonafide(pk=s2).text)
        with self.tenant():
            CustomUser.objects.filter(pk=self.stud2.pk).update(gender='')
        self.assertIn('Stu Two is a bonafide', self.bonafide(pk=s2).text)

    def test_02_numbers_are_gapless_per_kind_and_year_and_never_reused(self):
        from certificates import services
        from certificates.models import Certificate
        numbers = [self.bonafide().display_number for _ in range(3)]
        self.assertEqual(numbers, ['BC/2026-27/0001', 'BC/2026-27/0002', 'BC/2026-27/0003'])
        self.assertEqual(self.tc().display_number, 'TC/2026-27/0001')
        with self.tenant():
            services.cancel(Certificate.objects.get(kind='bonafide', number=3), 'Typing mistake', self.admin)
        self.assertEqual(self.bonafide().display_number, 'BC/2026-27/0004')
        self.assertEqual(self.bonafide(day=datetime.date(2027, 7, 1)).display_number, 'BC/2027-28/0001')
        with self.tenant(), self.assertRaises(IntegrityError), transaction.atomic():
            first = Certificate.objects.get(kind='bonafide', number=1, academic_year='2026-27')
            Certificate.objects.create(kind='bonafide', academic_year='2026-27', number=1, student=first.student, code='DUPLICATE123',
                                       text='x', issued_on=DAY)

    def test_03_an_issued_certificate_is_frozen(self):
        from academics.models import Section
        from main_app.models import CustomUser
        certificate = self.bonafide()
        with self.tenant():
            CustomUser.objects.filter(pk=self.stud1.pk).update(first_name='Changed')
            student = self.student()
            student.section = Section.objects.get(pk=self.sec2)
            student.save()
        page = self.as_user(self.admin).get('/certificates/%d/' % certificate.pk)
        self.assertContains(page, GOLDEN)
        self.assertNotContains(page, 'Changed')

    def test_04_tc_warnings_fields_and_only_one(self):
        from certificates.models import Certificate
        client = self.as_user(self.admin)
        page = client.get('/certificates/student/%d/' % self.s1)
        self.assertContains(page, 'id="tc-warnings"')
        self.assertContains(page, 'Still enrolled in <strong>1</strong> class(es)')
        today = timezone.localdate().isoformat()
        form = {'date_of_leaving': today, 'reason': 'Course completed', 'conduct': 'Good', 'remarks': ''}
        future = client.post('/certificates/student/%d/tc/' % self.s1, dict(form, confirm='on', date_of_leaving='2999-01-01'))
        self.assertContains(future, 'cannot be in the future', status_code=400)
        unconfirmed = client.post('/certificates/student/%d/tc/' % self.s1, form)
        self.assertEqual(unconfirmed.status_code, 400)
        self.assertContains(unconfirmed, 'Tick this to confirm', status_code=400)
        response = client.post('/certificates/student/%d/tc/' % self.s1, dict(form, confirm='on'))
        with self.tenant():
            tc = Certificate.objects.get(kind='tc')
        self.assertRedirects(response, '/certificates/%d/' % tc.pk, fetch_redirect_response=False)
        page = client.get('/certificates/%d/' % tc.pk)
        for text in ('TRANSFER CERTIFICATE', 'Course completed', 'Admitted with the batch of', '2025', 'Conduct and character'):
            self.assertContains(page, text)
        again = client.post('/certificates/student/%d/tc/' % self.s1, dict(form, confirm='on'))
        self.assertEqual(again.status_code, 400)
        self.assertContains(client.get('/certificates/student/%d/' % self.s1), 'already has a valid transfer certificate')

    def test_04_tc_fees_due_is_a_warning(self):
        from fees import services as fees
        from fees.models import FeeHead, FeeStructure, Instalment, InstalmentAmount
        with self.tenant():
            head = FeeHead.objects.create(name='Tuition', order=1)
            structure = FeeStructure.objects.create(name='C1 2025', batch_id=self.batch1)
            inst = Instalment.objects.create(structure=structure, number=1, name='Instalment 1', due_date=datetime.date(2026, 7, 15))
            InstalmentAmount.objects.create(instalment=inst, head=head, amount=4200000)
            fees.apply_structure(structure, self.admin)
        self.assertContains(self.as_user(self.admin).get('/certificates/student/%d/' % self.s1), 'Fees still due: <strong>Rs 42,000')
        self.assertEqual(self.tc().display_number[:2], 'TC')


class CancelAndCheckTests(CertWorld):
    def test_05_cancel_needs_a_reason_and_is_shown_everywhere(self):
        from certificates.models import Certificate
        certificate = self.bonafide()
        client = self.as_user(self.admin)
        client.post('/certificates/%d/cancel/' % certificate.pk, {'reason': 'no'})
        with self.tenant():
            self.assertEqual(Certificate.objects.get(pk=certificate.pk).status, 'valid')
        client.post('/certificates/%d/cancel/' % certificate.pk, {'reason': 'Wrong purpose typed'})
        with self.tenant():
            certificate.refresh_from_db()
            self.assertEqual(Certificate.objects.count(), 1)
        self.assertEqual((certificate.status, certificate.cancel_reason), ('cancelled', 'Wrong purpose typed'))
        self.assertContains(client.get('/certificates/%d/' % certificate.pk), 'id="cert-cancelled"')
        self.assertContains(self.client_anon().get('/verify/%s/' % certificate.code), 'Cancelled.')

    def test_05_the_cancel_rules_hold_in_the_service_too(self):
        from certificates import services
        certificate = self.bonafide()
        with self.tenant():
            for reason in ('no', 'x' * 301):
                with self.assertRaises(services.CertificateError):
                    services.cancel(certificate, reason, self.admin)
            services.cancel(certificate, 'Issued in error', self.admin)
            with self.assertRaisesMessage(services.CertificateError, 'already cancelled'):
                services.cancel(certificate, 'Issued in error again', self.admin)
            certificate.refresh_from_db()
        self.assertEqual(certificate.cancel_reason, 'Issued in error')

    def client_anon(self, host=None):
        from django.test import Client

        from colleges.tests.base import HOST_A
        return Client(HTTP_HOST=host or HOST_A)

    def test_06_the_check_page_shows_only_what_proves_it(self):
        certificate = self.bonafide()
        page = self.client_anon().get('/verify/%s/' % certificate.code.lower())
        self.assertContains(page, 'Valid.')
        for shown in ('BC/2026-27/0001', 'Stu One', '11 Dec 2026', 'College A'):
            self.assertContains(page, shown)
        for hidden in ('21CS001', 'Mr Sib', 'bank loan', 'C1'):
            self.assertNotContains(page, hidden)
        self.assertEqual(page['X-Robots-Tag'], 'noindex, nofollow')
        wrong = self.client_anon().get('/verify/ABCDEFGHJKMN/')
        long = self.client_anon().get('/verify/%s/' % ('A' * 40))
        self.assertEqual((wrong.status_code, long.status_code), (404, 404))
        self.assertEqual(wrong.content, long.content)
        self.assertContains(wrong, 'No certificate with this code', status_code=404)

    def test_08_college_b_cannot_open_college_a_certificates(self):
        certificate = self.bonafide()
        admin_b = self.make_user(self.college_b, 'admin@b.in', '1', 'Bee', 'Admin')
        client = self.client_for(self.college_b, admin_b)
        self.assertEqual(client.get('/certificates/%d/' % certificate.pk).status_code, 404)
        self.assertNotContains(client.get('/certificates/'), 'BC/2026-27/0001')
        self.assertEqual(self.client_anon(HOST_B).get('/verify/%s/' % certificate.code).status_code, 404)


class AccessTests(CertWorld):
    def test_07_who_can_do_what(self):
        certificate = self.bonafide()
        admin, principal = self.as_user(self.admin), self.as_user(self.principal)
        for path in ('/certificates/', '/certificates/%d/' % certificate.pk):
            self.assertEqual(admin.get(path).status_code, 200, path)
            self.assertEqual(principal.get(path).status_code, 200, path)
        self.assertEqual(admin.get('/certificates/student/%d/' % self.s1).status_code, 200)
        self.assertNotContains(principal.get('/certificates/%d/' % certificate.pk), 'Cancel this certificate')
        posts = ('/certificates/student/%d/bonafide/' % self.s1, '/certificates/student/%d/tc/' % self.s1,
                 '/certificates/%d/cancel/' % certificate.pk, '/certificates/settings/')
        for path in posts:
            self.assertEqual(principal.post(path, {'purpose': 'passport', 'reason': 'Because I can'}).status_code, 403, path)
        with self.tenant():
            from academics.models import Department
            Department.objects.filter(pk=self.dept1).update(head=self.staff1.staff)
        for user in (self.staff1, self.staff2, self.accounts, self.stud1):
            client = self.as_user(user)
            for path in ('/certificates/', '/certificates/%d/' % certificate.pk, '/certificates/student/%d/' % self.s1) + posts:
                self.assertEqual(client.post(path).status_code if path in posts else client.get(path).status_code, 403, (user.email, path))
        self.assertContains(admin.get('/students/%d/' % self.s1), 'id="certificates-link"')
        found = admin.get('/certificates/?q=21cs001')
        self.assertContains(found, '/certificates/student/%d/' % self.s1)

    def test_bonafide_from_the_page_and_other_purpose(self):
        client = self.as_user(self.admin)
        self.assertContains(client.post('/certificates/student/%d/bonafide/' % self.s1, {'purpose': 'other', 'other': ''}),
                            'Type the purpose.', status_code=400)
        response = client.post('/certificates/student/%d/bonafide/' % self.s1, {'purpose': 'other', 'other': 'Hostel admission'})
        self.assertEqual(response.status_code, 302)
        self.assertContains(client.get(response['Location']), 'for the purpose of Hostel admission.')

    def test_a_student_without_a_section_gets_no_certificate(self):
        from main_app.models import Student
        with self.tenant():
            Student.objects.filter(pk=self.s1).update(section=None)
        response = self.as_user(self.admin).post('/certificates/student/%d/bonafide/' % self.s1, {'purpose': 'passport'})
        self.assertContains(response, 'has no section', status_code=400)

    def test_09_settings_print_and_audit(self):
        from audit_trail.models import AuditLog
        client = self.as_user(self.admin)
        response = client.post('/certificates/settings/', {'affiliation': 'Affiliated to Anna University, Chennai', 'address': '1 College Road',
                                                           'place': 'Madurai', 'signatory': 'Principal in charge'})
        self.assertEqual(response.status_code, 302)
        certificate = self.bonafide()
        page = client.get('/certificates/%d/' % certificate.pk)
        for text in ('Affiliated to Anna University, Chennai', '1 College Road', 'Place: Madurai', 'Principal in charge'):
            self.assertContains(page, text)
        with self.tenant():
            entry = AuditLog.objects.filter(model_label='certificates.CertificateSettings').latest('id')
        self.assertEqual(entry.actor_email, 'admin@a.in')
        self.assertTrue({'affiliation', 'place', 'signatory'} <= set(entry.changes))

    def test_10_issue_and_cancel_are_audited_and_erasure_removes_the_name(self):
        from academics import services as academics
        from academics.models import Enrolment
        from audit_trail.models import AuditLog
        from certificates.models import Certificate
        from privacy import services as privacy
        client = self.as_user(self.admin)
        client.post('/certificates/student/%d/bonafide/' % self.s1, {'purpose': 'passport'})
        with self.tenant():
            certificate = Certificate.objects.get()
        client.post('/certificates/%d/cancel/' % certificate.pk, {'reason': 'Issued twice by mistake'})
        with self.tenant():
            actions = list(AuditLog.objects.filter(model_label='certificates.Certificate').order_by('id').values_list('action', 'actor_email'))
            for enrolment in Enrolment.objects.filter(student_id=self.s1):
                academics.withdraw(enrolment)
            privacy.erase(self.student(), self.admin)
            certificate.refresh_from_db()
        self.assertEqual(actions[0], ('create', 'admin@a.in'))
        self.assertIn(('update', 'admin@a.in'), actions)
        self.assertEqual((certificate.fields['name'], certificate.fields['parent'], certificate.fields['roll_number']), ('Erased', 'Erased', ''))
        self.assertNotIn('Stu One', certificate.text)
        self.assertNotIn('21CS001', certificate.text)
        self.assertContains(self.client_anon().get('/verify/%s/' % certificate.code), 'Erased')

    def client_anon(self):
        from django.test import Client

        from colleges.tests.base import HOST_A
        return Client(HTTP_HOST=HOST_A)
