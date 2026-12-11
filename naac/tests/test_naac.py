"""Checks 1-10 of docs/NAAC_ACCEPTANCE.md: the NAAC data pack.

World (main_app/tests/world.py), with the term moved to Jul-Dec 2025 so 2025-26 is known exactly:
- CSE (Maths MA101 to stud1, stud2 in sec1) and ECE (Physics PH101 to stud3 in sec2), both batch 2025, 8 semesters.
- An even term Jan-Jun 2026 with an elective CS201 to sec1, and an empty term Jul-Dec 2026.
- Batch C1 (CSE) 2022 (ends in 2025-26) with one student, Old Timer, who takes no class.
- staff1 and staff2 teach; a third teacher left (inactive).
- Maths has one CO; an internal test of Maths was locked in March 2026; attendance was taken in January 2026.
"""
import datetime
import io

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from openpyxl import load_workbook

from main_app.tests.world import WorldTestCase

D = datetime.date
Y2025 = 2025


class NaacWorld(WorldTestCase):
    def setUp(self):
        super().setUp()
        from academics.models import AcademicTerm, Batch, Enrolment, Section, Subject, SubjectOffering
        from obe.models import Assessment, CourseOutcome
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        self.old = self.make_user(self.college_a, 'old@a.in', '3', 'Old', 'Timer')
        self.left = self.make_user(self.college_a, 'left@a.in', '2', 'Left', 'Teacher')
        with self.tenant():
            AcademicTerm.objects.filter(pk=self.term).update(start_date=D(2025, 7, 1), end_date=D(2025, 12, 31))
            even = AcademicTerm.objects.create(name='2025-26 EVEN', start_date=D(2026, 1, 1), end_date=D(2026, 6, 30))
            AcademicTerm.objects.create(name='2026-27 ODD', start_date=D(2026, 7, 1), end_date=D(2026, 12, 31))
            sec1 = Section.objects.get(pk=self.sec1)
            elective = Subject.objects.create(programme_id=self.prog1, regulation_id=self.reg1, semester=2, code='CS201', name='Data mining', credits=3)
            self.elective = SubjectOffering.objects.create(subject=elective, section=sec1, term=even, faculty=self.staff1.staff, kind='elective')
            Enrolment.objects.create(offering=self.elective, student=self.stud1.student)
            old_batch = Batch.objects.create(programme_id=self.prog1, regulation_id=self.reg1, start_year=2022)
            self.old.student.section = Section.objects.create(batch=old_batch, name='A')
            self.old.student.save()
            self.left.is_active = False
            self.left.save()
            CourseOutcome.objects.create(subject_id=self.subject1, code='CO1', statement='Solve equations', bloom_level='L3')
            Assessment.objects.create(offering_id=self.sub1, name='Internal 1', status='locked',
                                      locked_at=datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC))

    def tenant(self):
        return tenant_context(self.college_a)

    def summary(self, first=Y2025, college=None):
        from naac import frameworks, services
        with tenant_context(college or self.college_a):
            return {m.code: v for m, v in frameworks.summary(services.facts(services.Year(first)))}

    def text(self, first=Y2025):
        return {code: v.text for code, v in self.summary(first).items()}

    def book(self, user=None, first=Y2025):
        response = self.as_user(user or self.admin).get('/naac/export/?year=%d' % first)
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(response.content))


class CountingTests(NaacWorld):
    def test_01_golden_year_on_the_page_and_in_the_file(self):
        expected = {
            'EP 1.1': '2', 'EP 1.2': '3', 'EP 2.1': '3', 'EP 2.2': '1', 'EP 3.1': '2', 'EP 3.2': 'not entered',
            '1.2.1': '1 of 2 (50.00%)', '2.1.1': 'not entered', '2.2.2': '1.50 : 1 (3 students, 2 teachers)',
            '2.6.1': '1 of 3 (33.33%)', '5.1.1': '0 student(s), Rs 0.00 (0.00% of students)',
            '6.2.3': 'C. Any 2: Administration, Examination',
            '2.6.2': '3 class(es) and 1 outgoing batch(es): see the attainment sheets of the download',
        }
        got = self.text()
        for code, value in expected.items():
            self.assertEqual(got[code], value, code)
        page = self.as_user(self.admin).get('/naac/?year=2025')
        for value in expected.values():
            self.assertContains(page, value)
        rows = {r[0]: r[2] for r in self.book()['Summary'].iter_rows(min_row=2, values_only=True)}
        for code, value in expected.items():
            self.assertEqual(rows[code], value, code)

    def test_02_year_edges(self):
        from academics.models import Enrolment
        from naac import services
        with self.tenant():
            gone = self.make_user(self.college_a, 'gone@a.in', '3', 'Gone', 'Before')
            late = self.make_user(self.college_a, 'late@a.in', '3', 'Gone', 'Later')
            Enrolment.objects.create(offering_id=self.sub1, student=gone.student, status='withdrawn', withdrawn_on=D(2025, 6, 20))
            Enrolment.objects.create(offering_id=self.sub1, student=late.student, status='withdrawn', withdrawn_on=D(2025, 8, 1))
            self.assertEqual([y.first for y in services.years(D(2026, 12, 11))], [2026, 2025])
        self.assertEqual(self.text()['EP 2.1'], '4')
        next_year = self.text(2026)
        self.assertEqual((next_year['EP 1.2'], next_year['EP 2.1'], next_year['1.2.1']), ('0', '0', '0 of 0'))
        self.assertEqual(self.as_user(self.admin).get('/naac/?year=2031').status_code, 404)
        from academics.models import AcademicTerm, SubjectOffering
        with self.tenant():  # a term across 1 July belongs to both years
            summer = AcademicTerm.objects.create(name='Summer 2026', start_date=D(2026, 5, 1), end_date=D(2026, 8, 31))
            offering = SubjectOffering.objects.get(pk=self.sub2)
            SubjectOffering.objects.create(subject=offering.subject, section=offering.section, faculty=offering.faculty, term=summer)
        self.assertEqual((self.text()['EP 1.2'], self.text(2026)['EP 1.2']), ('3', '1'))

    def test_10_every_metric_of_the_framework_has_a_value_on_the_page(self):
        from naac import frameworks
        page = self.as_user(self.admin).get('/naac/?year=2025').content.decode()
        for metric in frameworks.CURRENT.metrics:
            self.assertTrue(metric.code and metric.title and metric.source and callable(metric.value), metric)
            self.assertIn('data-metric="%s"' % metric.code, page)
            self.assertTrue(self.summary()[metric.code].text.strip(), metric.code)
        self.assertEqual(len({m.code for m in frameworks.CURRENT.metrics}), len(frameworks.CURRENT.metrics))


class FigureTests(NaacWorld):
    FORM = {'year': '2025', 'sanctioned_seats': '', 'sanctioned_posts': '', 'phd_teachers': '', 'teaching_years': ''}

    def post(self, user, **values):
        data = dict(self.FORM, **values)
        return self.as_user(user).post('/naac/figures/', data)

    def test_03_typed_figures_make_the_percentages_and_are_audited(self):
        from audit_trail.models import AuditLog
        self.assertIn('Sanctioned seats', self.summary()['2.1.1'].missing)
        response = self.post(self.admin, sanctioned_seats='60', sanctioned_seats_note='University letter 12/2025', sanctioned_posts='10',
                             phd_teachers='1', teaching_years='17')
        self.assertRedirects(response, '/naac/?year=2025', fetch_redirect_response=False)
        got = self.text()
        self.assertEqual(got['2.1.1'], '3 of 60 (5.00%)')
        self.assertEqual(got['2.4.1'], '2 of 10 (20.00%)')
        self.assertEqual(got['2.4.2'], '1 of 2 (50.00%)')
        self.assertEqual(got['2.4.3'], '8.50 years on average (17 years, 2 teachers)')
        self.assertEqual(got['EP 3.2'], '10')
        self.assertEqual(self.text(2026)['2.1.1'], 'not entered')  # figures belong to one year
        self.post(self.admin, sanctioned_posts='10', phd_teachers='1', teaching_years='17')  # seats cleared
        self.assertEqual(self.text()['2.1.1'], 'not entered')
        with self.tenant():
            entries = list(AuditLog.objects.filter(model_label='naac.YearFigure').order_by('id').values_list('action', 'actor_email'))
        self.assertEqual(entries, [('create', 'admin@a.in')] * 4 + [('delete', 'admin@a.in')])

    def test_04_only_the_admin_types_figures_and_bad_numbers_save_nothing(self):
        from naac.models import YearFigure
        with self.tenant():
            from academics.models import Department
            Department.objects.filter(pk=self.dept1).update(head=self.staff1.staff)
        for user in (self.principal, self.staff1, self.accounts, self.stud1):
            self.assertEqual(self.post(user, sanctioned_seats='60').status_code, 403, user.email)
        for bad in ('-1', '100001', 'many'):
            response = self.post(self.admin, sanctioned_seats=bad, sanctioned_posts='10')
            self.assertEqual(response.status_code, 400, bad)
            self.assertContains(response, 'Nothing was saved', status_code=400)
        with self.tenant():
            self.assertFalse(YearFigure.objects.exists())


class AccessAndFileTests(NaacWorld):
    def test_05_who_can_look(self):
        with self.tenant():
            from academics.models import Department
            Department.objects.filter(pk=self.dept1).update(head=self.staff1.staff)
        for user in (self.admin, self.principal):
            self.assertEqual(self.as_user(user).get('/naac/?year=2025').status_code, 200, user.email)
            self.assertEqual(self.as_user(user).get('/naac/export/?year=2025').status_code, 200, user.email)
        self.assertNotContains(self.as_user(self.principal).get('/naac/?year=2025'), 'Save figures')
        for user in (self.staff1, self.staff2, self.accounts, self.stud1):
            for path in ('/naac/?year=2025', '/naac/export/?year=2025'):
                self.assertEqual(self.as_user(user).get(path).status_code, 403, (user.email, path))
        self.assertContains(self.as_user(self.principal).get('/dashboard/'), 'id="nav-naac"')

    def test_07_the_file_its_sheets_safe_cells_and_the_audit_entry(self):
        from audit_trail.models import AuditLog
        with self.tenant():
            self.stud2.first_name = '=HYPERLINK("http://x")'
            self.stud2.save()
        book = self.book(self.principal)
        self.assertEqual(book.sheetnames[:2], ['Read me', 'Summary'])
        self.assertTrue({'EP 2.1 Students', 'EP 3.1 Teachers', '5.1 Scholarships', '2.6.2 Course attainment',
                         '2.6.2 Programme attainment', '6.2.3 E-governance'} <= set(book.sheetnames))
        readme = ' '.join(str(c) for row in book['Read me'].iter_rows(values_only=True) for c in row if c)
        self.assertIn('AQAR for affiliated / constituent UG colleges', readme)
        self.assertIn('Check every figure against NAAC', readme)
        self.assertIn('2025-26', readme)
        names = [row[1] for row in book['EP 2.1 Students'].iter_rows(min_row=2, values_only=True)]
        self.assertIn('\'=HYPERLINK("http://x") Two', names)
        self.assertEqual(len(names), 3)
        courses = list(book['2.6.2 Course attainment'].iter_rows(min_row=2, values_only=True))
        self.assertEqual(sorted(r[1] for r in courses), ['CS201', 'MA101', 'PH101'])
        self.assertEqual([r[0] for r in book['2.6.2 Programme attainment'].iter_rows(min_row=2, values_only=True)], ['C1 2022'])
        with self.tenant():
            entry = AuditLog.objects.filter(model_label='naac.DataPack').latest('id')
        self.assertEqual((entry.action, entry.object_repr, entry.actor_email), ('export', 'NAAC data pack 2025-26', 'principal@a.in'))

    def test_08_college_b_sees_nothing_of_college_a(self):
        admin_b = self.make_user(self.college_b, 'admin@b.in', '1', 'Bee', 'Admin')
        got = {code: v.text for code, v in self.summary(college=self.college_b).items()}
        self.assertEqual((got['EP 1.1'], got['EP 2.1'], got['EP 3.1']), ('0', '0', '0'))
        client = self.client_for(self.college_b, admin_b)
        page = client.get('/naac/').content.decode()
        self.assertNotIn('Maths', page)
        content = client.get('/naac/export/').content
        book = load_workbook(io.BytesIO(content))
        cells = ' '.join(str(c) for ws in book for row in ws.iter_rows(values_only=True) for c in row if c)
        for word in ('Stu One', 'MA101', 'Sita', 'CSE'):
            self.assertNotIn(word, cells)

    def test_09_the_page_does_not_grow_with_students_or_classes(self):
        from academics.models import Enrolment, SubjectOffering
        client = self.as_user(self.admin)
        client.get('/naac/?year=2025')

        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(client.get('/naac/?year=2025').status_code, 200)
            return len(queries)
        before = count()
        with self.tenant():
            for n in range(15):
                user = self.make_user(self.college_a, 'more%d@a.in' % n, '3', 'More', str(n))
                Enrolment.objects.create(offering_id=self.sub2, student=user.student)
            offering = SubjectOffering.objects.get(pk=self.sub2)
            from academics.models import AcademicTerm
            SubjectOffering.objects.create(subject=offering.subject, section=offering.section, faculty=offering.faculty,
                                           term=AcademicTerm.objects.get(name='2025-26 EVEN'))
        self.assertEqual(count(), before)


class ScholarshipTests(NaacWorld):
    """Check 6. Concession entries are dated the day they are applied, so this runs in the current year."""

    def test_06_government_and_college_scholarships(self):
        from django.utils import timezone

        from fees import services as fees
        from fees.models import Concession, FeeHead, FeeStructure, Instalment, InstalmentAmount, LedgerEntry
        from naac import services
        rs = 100
        with self.tenant():
            head = FeeHead.objects.create(name='Tuition', order=1)
            structure = FeeStructure.objects.create(name='CSE 2025', batch_id=self.batch1)
            inst = Instalment.objects.create(structure=structure, number=1, name='Instalment 1', due_date=D(2027, 1, 15))
            InstalmentAmount.objects.create(instalment=inst, head=head, amount=40000 * rs)
            fees.apply_structure(structure, self.accounts)
            s1, s2 = self.stud1.student, self.stud2.student
            fees.request_concession(s1, self.admin, approve=True, kind='amount', amount=10000 * rs, reason='government')
            fees.request_concession(s2, self.admin, approve=True, kind='percent', percent=25, reason='merit')
            fees.request_concession(s2, self.accounts, approve=False, kind='amount', amount=5000 * rs, reason='sibling')
            rejected = fees.request_concession(s1, self.accounts, approve=False, kind='amount', amount=1000 * rs, reason='merit')
            fees.decide_concession(rejected, self.admin, approve=False)
            self.assertFalse(LedgerEntry.objects.filter(concession__status__in=('rejected', 'requested')).exists())
            year = services.year_of(timezone.localdate())
            self.assertEqual(services.scholarships(year), {"government": (1, 10000 * rs), "college": (1, 10000 * rs)})
            entry = LedgerEntry.objects.get(student=s1, kind='concession')
            LedgerEntry.objects.create(student=s1, instalment=inst, head=head, kind='concession', amount=-entry.amount, reverses=entry,
                                       on_date=timezone.localdate())  # reversed: nothing left for stud1
            self.assertEqual(services.scholarships(year), {'government': (0, 0), 'college': (1, 10000 * rs)})
            self.assertEqual(services.scholarships(services.Year(year.first - 1)), {'government': (0, 0), 'college': (0, 0)})
            self.assertEqual(Concession.objects.filter(status='approved').count(), 2)
        text = self.text(year.first)
        self.assertEqual(text['5.1.2'], '1 student(s), Rs 10,000.00')  # no classes this year: no share of students
