"""CO-PO pages and rules (docs/CO_PO_ACCEPTANCE.md, checks 1-12) on the access-control world.

World: sub1 = Maths offering (subject1, programme C1, regulation reg1) taught by staff1, students stud1 and stud2;
sub2 = Physics (programme C2) taught by staff2. Here subject1 gets CO1-CO3 mapped to PO1 with strengths 3, 2, 1.
"""
import io
import time
from decimal import Decimal as D

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from openpyxl import load_workbook

from main_app.tests.world import WorldTestCase


class ObeWorld(WorldTestCase):
    def setUp(self):
        super().setUp()
        from obe.models import CoPoMap, CourseOutcome, ProgrammeOutcome
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        with self.tenant():
            self.co = {}
            for i in (1, 2, 3):
                self.co[i] = CourseOutcome.objects.create(subject_id=self.subject1, code='CO%d' % i, statement='Outcome %d' % i, order=i).pk
            self.po1 = ProgrammeOutcome.objects.get(po_set='NBA_UG_ENGG_GAPC4', code='PO1').pk
            self.po2 = ProgrammeOutcome.objects.get(po_set='NBA_UG_ENGG_GAPC4', code='PO2').pk
            for i, strength in ((1, 3), (2, 2), (3, 1)):
                CoPoMap.objects.create(course_outcome_id=self.co[i], outcome_id=self.po1, strength=strength)
            self.s1, self.s2 = self.stud_ids['stud1@a.in'], self.stud_ids['stud2@a.in']

    def tenant(self):
        return tenant_context(self.college_a)

    def make_assessment(self, questions=((10, {1: 100}), (10, {1: 60, 2: 40})), name='Internal 1'):
        from obe.models import Assessment, Question, QuestionCO
        with self.tenant():
            a = Assessment.objects.create(offering_id=self.sub1, name=name)
            qs = []
            for n, (mx, shares) in enumerate(questions, start=1):
                q = Question.objects.create(assessment=a, label='Q%d' % n, max_marks=mx, order=n)
                for co, share in shares.items():
                    QuestionCO.objects.create(question=q, course_outcome_id=self.co[co], share=share)
                qs.append(q.pk)
            return a.pk, qs

    def post_marks(self, user, assessment, values, **extra):
        data = {'m_%d_%d' % key: v for key, v in values.items()}
        data.update(extra)
        return self.as_user(user).post('/obe/assessment/%d/marks/' % assessment, data)

    def marks(self, assessment):
        from obe.models import Mark
        with self.tenant():
            return {(m.student_id, m.question_id): ('AB' if m.absent else m.marks) for m in Mark.objects.filter(question__assessment_id=assessment)}


class TeacherFlowTests(ObeWorld):
    def test_teacher_adds_an_assessment_questions_and_marks_and_sees_the_levels(self):
        client = self.as_user(self.staff1)
        r = client.post('/obe/offering/%d/assessment/new/' % self.sub1, {'name': 'Internal 1', 'kind': 'test'})
        self.assertEqual(r.status_code, 302)
        from obe.models import Assessment, Question
        with self.tenant():
            a = Assessment.objects.get(offering_id=self.sub1).pk
        r = client.post('/obe/assessment/%d/' % a, {'label': 'Q1', 'max_marks': '10', 'bloom_level': 'L2',
                                                     'co_%d' % self.co[1]: '100'})
        self.assertEqual(r.status_code, 302)
        with self.tenant():
            q = Question.objects.get(assessment_id=a).pk
        r = self.post_marks(self.staff1, a, {(self.s1, q): '8', (self.s2, q): '5'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.marks(a), {(self.s1, q): D('8'), (self.s2, q): D('5')})
        page = client.get('/obe/offering/%d/' % self.sub1).content.decode()
        self.assertIn('data-co="CO1"><td>CO1</td><td>2</td><td>1</td><td>50.00</td>', page)  # 1 of 2 attain: 50% -> level 1
        self.assertIn('data-po="PO1"><strong>1.00</strong>', page)  # only CO1 has a level: 1 x 3 / 3

    def test_check_3_shares_must_add_up_to_100(self):
        a, _q = self.make_assessment()
        r = self.as_user(self.staff1).post('/obe/assessment/%d/' % a, {'label': 'Q9', 'max_marks': '5',
                                                                       'co_%d' % self.co[1]: '60', 'co_%d' % self.co[2]: '30'})
        self.assertContains(r, 'must add up to 100')
        from obe.models import Question
        with self.tenant():
            self.assertFalse(Question.objects.filter(label='Q9').exists())

    def test_check_7_marks_above_the_maximum_or_below_zero_or_not_numbers_are_refused_and_nothing_is_saved(self):
        a, (q1, q2) = self.make_assessment()
        for bad in ('11', '-1', 'x', '1.234', 'NaN'):
            r = self.post_marks(self.staff1, a, {(self.s1, q1): '5', (self.s2, q1): bad})
            self.assertEqual(r.status_code, 200, bad)
            self.assertEqual(self.marks(a), {}, bad)
        self.post_marks(self.staff1, a, {(self.s1, q1): '10', (self.s2, q1): 'ab', (self.s1, q2): '0'})
        self.assertEqual(self.marks(a), {(self.s1, q1): D('10'), (self.s2, q1): 'AB', (self.s1, q2): D('0')})

    def test_check_7_a_question_cannot_be_tagged_with_another_subjects_co(self):
        from django.core.exceptions import ValidationError

        from obe.models import CourseOutcome, QuestionCO
        a, (q1, _q2) = self.make_assessment()
        with self.tenant():
            other = CourseOutcome.objects.create(subject_id=self.subject2, code='CO1', statement='Physics outcome')
            row = QuestionCO(question_id=q1, course_outcome=other, share=100)
            with self.assertRaises(ValidationError):
                row.full_clean()
        # the form only offers this subject's COs: a posted share for another subject's CO is ignored, so the total is short
        r = self.as_user(self.staff1).post('/obe/assessment/%d/' % a, {'label': 'Q5', 'max_marks': '5', 'co_%d' % other.pk: '100'})
        self.assertContains(r, 'must add up to 100')


class MapAndRuleTests(ObeWorld):
    def test_check_7_the_map_refuses_outcomes_outside_the_set_and_bad_strengths(self):
        from obe.models import CoPoMap, ProgrammeOutcome
        with self.tenant():
            legacy = ProgrammeOutcome.objects.get(po_set='NBA_UG_ENGG_GAPC3', code='PO12').pk
            other_pso = ProgrammeOutcome.objects.create(programme_id=self.prog2, kind='PSO', code='PSO1', title='Other').pk
            before = sorted(CoPoMap.objects.values_list('course_outcome_id', 'outcome_id', 'strength'))
        client = self.as_user(self.admin)
        url = '/obe/subject/%d/' % self.subject1
        for key, value in (((self.co[1], legacy), '2'), ((self.co[1], other_pso), '2'), ((self.co[1], self.po2), '4'),
                           ((self.co[1], self.po2), '0')):
            client.post(url, {'save_map': '1', 'm_%d_%d' % key: value})
            with self.tenant():
                self.assertEqual(sorted(CoPoMap.objects.values_list('course_outcome_id', 'outcome_id', 'strength')), before, (key, value))
        with self.tenant():
            row = CoPoMap(course_outcome_id=self.co[1], outcome_id=legacy, strength=2)
            from django.core.exceptions import ValidationError
            with self.assertRaises(ValidationError):
                row.full_clean()

    def test_saving_the_map_adds_changes_and_removes_cells(self):
        from obe.models import CoPoMap
        data = {'save_map': '1', 'm_%d_%d' % (self.co[1], self.po1): '2', 'm_%d_%d' % (self.co[2], self.po2): '3',
                'm_%d_%d' % (self.co[3], self.po1): ''}
        self.as_user(self.admin).post('/obe/subject/%d/' % self.subject1, data)
        with self.tenant():
            got = sorted(CoPoMap.objects.values_list('course_outcome_id', 'outcome_id', 'strength'))
        self.assertEqual(got, sorted([(self.co[1], self.po1, 2), (self.co[2], self.po2, 3)]))

    def test_check_2_a_rule_change_is_a_new_version_and_the_old_one_is_kept(self):
        from django.core.exceptions import ValidationError

        from obe.models import AttainmentRule
        a, (q1,) = self.make_assessment(questions=((10, {1: 100}),))
        self.post_marks(self.staff1, a, {(self.s1, q1): '6', (self.s2, q1): '5'})
        client = self.as_user(self.admin)
        page = client.get('/obe/offering/%d/' % self.sub1).content.decode()
        self.assertIn('data-co="CO1"><td>CO1</td><td>2</td><td>1</td><td>50.00</td>', page)
        base = {'po-po_set': 'NBA_UG_ENGG_GAPC4', 'rule-target_mode': 'fixed', 'rule-threshold_pct': '60', 'rule-level3_pct': '70',
                'rule-level2_pct': '60', 'rule-level1_pct': '50', 'rule-absent_policy': 'exclude', 'rule-course_po_formula': 'weighted',
                'rule-po_target': '2'}
        client.post('/obe/regulation/%d/' % self.reg1, base)
        client.post('/obe/regulation/%d/' % self.reg1, dict(base, **{'rule-threshold_pct': '50'}))
        with self.tenant():
            self.assertEqual(list(AttainmentRule.objects.filter(regulation_id=self.reg1).values_list('version', 'threshold_pct')),
                             [(1, D('60')), (2, D('50'))])
            with self.assertRaises(ValidationError):
                AttainmentRule.objects.get(version=1).save()
        page = client.get('/obe/offering/%d/' % self.sub1).content.decode()
        self.assertIn('data-co="CO1"><td>CO1</td><td>2</td><td>2</td><td>100.00</td>', page)
        r = client.post('/obe/regulation/%d/' % self.reg1, dict(base, **{'rule-level1_pct': '80'}))  # bands must rise
        self.assertEqual(r.status_code, 200)
        with self.tenant():
            self.assertEqual(AttainmentRule.objects.filter(regulation_id=self.reg1).count(), 2)


class AccessTests(ObeWorld):
    def test_check_8_another_teacher_gets_403_everywhere_on_this_offering(self):
        a, (q1, _q2) = self.make_assessment()
        client = self.as_user(self.staff2)
        for path in ('/obe/offering/%d/' % self.sub1, '/obe/offering/%d/export/' % self.sub1, '/obe/assessment/%d/' % a,
                     '/obe/assessment/%d/marks/' % a, '/obe/offering/%d/assessment/new/' % self.sub1, '/obe/subject/%d/' % self.subject1):
            self.assertEqual(client.get(path).status_code, 403, path)
        for path in ('/obe/assessment/%d/marks/' % a, '/obe/assessment/%d/lock/' % a, '/obe/question/%d/delete/' % q1,
                     '/obe/offering/%d/snapshot/' % self.sub1, '/obe/assessment/%d/' % a):
            self.assertEqual(client.post(path, {'m_%d_%d' % (self.s1, q1): '3', 'label': 'X', 'max_marks': '1'}).status_code, 403, path)
        self.assertEqual(self.marks(a), {})

    def test_check_8_students_and_accounts_get_403_and_management_only_reads(self):
        a, _q = self.make_assessment()
        for user in (self.stud1, self.accounts):
            for path in ('/obe/', '/obe/offering/%d/' % self.sub1, '/obe/batch/%d/' % self.batch1):
                self.assertEqual(self.as_user(user).get(path).status_code, 403, (user.email, path))
        client = self.as_user(self.principal)
        for path in ('/obe/', '/obe/offering/%d/' % self.sub1, '/obe/offering/%d/export/' % self.sub1, '/obe/batch/%d/' % self.batch1,
                     '/obe/batch/%d/export/' % self.batch1, '/obe/subject/%d/' % self.subject1):
            self.assertEqual(client.get(path).status_code, 200, path)
        for path in ('/obe/assessment/%d/' % a, '/obe/assessment/%d/marks/' % a, '/obe/regulation/%d/' % self.reg1,
                     '/obe/offering/%d/assessment/new/' % self.sub1):
            self.assertEqual(client.get(path).status_code, 403, path)
        self.assertEqual(client.post('/obe/subject/%d/' % self.subject1, {'save_map': '1'}).status_code, 403)
        self.assertEqual(client.post('/obe/offering/%d/snapshot/' % self.sub1).status_code, 403)

    def test_a_teacher_reads_the_cos_of_a_subject_they_teach_but_cannot_change_them(self):
        client = self.as_user(self.staff1)
        self.assertContains(client.get('/obe/subject/%d/' % self.subject1), 'Outcome 1')
        self.assertEqual(client.post('/obe/subject/%d/' % self.subject1, {'co-code': 'CO9', 'co-statement': 'x'}).status_code, 403)
        self.assertEqual(client.post('/obe/co/%d/delete/' % self.co[1]).status_code, 403)

    def test_check_10_college_b_never_sees_college_a(self):
        from colleges.tests.base import HOST_B
        a, _q = self.make_assessment()
        b_admin = self.make_user(self.college_b, 'admin@b.in', '1', 'Bee', 'Admin')
        client = self.client_class(HTTP_HOST=HOST_B)
        from colleges.tests.base import EMAIL_BACKEND
        with tenant_context(self.college_b):
            client.force_login(b_admin, backend=EMAIL_BACKEND)
        for path in ('/obe/offering/%d/' % self.sub1, '/obe/assessment/%d/marks/' % a, '/obe/subject/%d/' % self.subject1,
                     '/obe/batch/%d/' % self.batch1):
            self.assertEqual(client.get(path).status_code, 404, path)
        self.assertNotContains(client.get('/obe/'), 'Maths')
        from obe.models import Assessment, CourseOutcome
        with tenant_context(self.college_b):
            self.assertEqual((Assessment.objects.count(), CourseOutcome.objects.count()), (0, 0))


class LockTests(ObeWorld):
    def test_check_9_after_locking_only_the_admin_changes_marks_and_only_with_a_reason(self):
        from audit_trail.models import AuditLog
        from obe.models import MarkChange
        a, (q1, _q2) = self.make_assessment()
        self.post_marks(self.staff1, a, {(self.s1, q1): '4'})
        self.assertEqual(self.as_user(self.staff1).post('/obe/assessment/%d/lock/' % a).status_code, 302)
        self.assertEqual(self.post_marks(self.staff1, a, {(self.s1, q1): '9'}).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).post('/obe/assessment/%d/' % a, {'label': 'Q7', 'max_marks': '1',
                                                                                     'co_%d' % self.co[1]: '100'}).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).post('/obe/assessment/%d/unlock/' % a).status_code, 403)
        self.assertEqual(self.post_marks(self.admin, a, {(self.s1, q1): '9'}).status_code, 200)  # no reason: refused
        self.assertEqual(self.marks(a), {(self.s1, q1): D('4')})
        self.post_marks(self.admin, a, {(self.s1, q1): '9'}, reason='Re-totalled after the student asked')
        self.assertEqual(self.marks(a), {(self.s1, q1): D('9')})
        with self.tenant():
            change = MarkChange.objects.get()
            self.assertEqual((change.changed, change.reason, change.changed_by_id), (1, 'Re-totalled after the student asked', self.admin.pk))
            entry = AuditLog.objects.filter(model_label='obe.Mark', action='update').latest('pk')
            self.assertEqual(entry.changes['marks'], ['4.00', '9.00'])

    def test_check_9_outcomes_maps_questions_and_rules_are_audited(self):
        from audit_trail.models import AuditLog
        self.make_assessment()
        with self.tenant():
            labels = set(AuditLog.objects.values_list('model_label', flat=True))
        self.assertTrue({'obe.CourseOutcome', 'obe.CoPoMap', 'obe.Assessment', 'obe.Question', 'obe.QuestionCO'} <= labels, labels)


class EvidenceTests(ObeWorld):
    def fill(self):
        a, (q1, q2) = self.make_assessment()
        self.post_marks(self.staff1, a, {(self.s1, q1): '8', (self.s1, q2): '9', (self.s2, q1): '3', (self.s2, q2): 'AB'})
        return a

    def test_check_12_the_excel_export_matches_the_page(self):
        self.fill()
        client = self.as_user(self.admin)
        page = client.get('/obe/offering/%d/' % self.sub1).content.decode()
        wb = load_workbook(io.BytesIO(client.get('/obe/offering/%d/export/' % self.sub1).content))
        for row in list(wb['CO attainment'].iter_rows(min_row=4, values_only=True)):
            code, _st, counted, attained, percent, level = row
            cells = '<td>%s</td><td>%s</td><td>%s</td><td>%s</td>' % (code, counted, attained, '%.2f' % percent if percent is not None else '-')
            self.assertIn(cells, page)
        matrix = list(wb['CO-PO matrix'].iter_rows(values_only=True))
        self.assertEqual(matrix[-1][0], 'Course value')
        self.assertIn('data-po="PO1"><strong>%.2f</strong>' % matrix[-1][1], page)

    def test_a_snapshot_keeps_the_numbers_the_rule_version_and_an_inputs_hash(self):
        from obe.models import AttainmentSnapshot
        self.fill()
        self.as_user(self.staff1).post('/obe/offering/%d/snapshot/' % self.sub1)
        with self.tenant():
            snap = AttainmentSnapshot.objects.get()
        self.assertEqual((snap.rule_version, len(snap.inputs_hash)), (0, 64))
        self.assertEqual([c['code'] for c in snap.results['cos']], ['CO1', 'CO2', 'CO3'])
        self.assertIn('PO1', snap.results['course_values'])

    def test_check_6_the_batch_page_averages_courses(self):
        self.fill()
        page = self.as_user(self.principal).get('/obe/batch/%d/' % self.batch1).content.decode()
        self.assertIn('data-po="PO1"', page)
        from academics.models import SubjectOffering
        from obe import services
        with self.tenant():
            value = services.offering_attainment(SubjectOffering.objects.get(pk=self.sub1))['values'][self.po1]
        self.assertIn('data-po="PO1" class=""><strong>%s</strong>' % value if value >= 2 else
                      'data-po="PO1" class="text-danger"><strong>%s</strong>' % value, page)


class SpeedTests(ObeWorld):
    def build(self, students, questions):
        from academics.models import Enrolment
        from audit_trail.bulk import bulk_create_audited
        from main_app.models import CustomUser, Student
        from obe.models import Mark
        a, qs = self.make_assessment(questions=[(10, {1 + n % 3: 100}) for n in range(questions)], name='Big %d' % students)
        with self.tenant():
            have = Enrolment.objects.filter(offering_id=self.sub1).count()
            for i in range(students - have):
                user = CustomUser.objects.create_user(email='bulk%d.%d@a.in' % (students, i), password=None, user_type='3',
                                                      first_name='S', last_name=str(i))
                Student.objects.filter(admin=user).update(section_id=self.sec1)
                Enrolment.objects.create(offering_id=self.sub1, student=user.student)
            ids = Enrolment.objects.filter(offering_id=self.sub1).values_list('student_id', flat=True)
            bulk_create_audited(Mark, [Mark(question_id=q, student_id=s, marks=D((s + q) % 11)) for q in qs for s in ids])

    def test_check_11_sixty_students_by_twenty_questions_under_a_second_with_fixed_queries(self):
        from academics.models import SubjectOffering
        from obe import services
        self.build(5, 3)
        with self.tenant():
            offering = SubjectOffering.objects.select_related('subject').get(pk=self.sub1)
            with CaptureQueriesContext(connection) as small:
                services.offering_attainment(offering)
        self.build(60, 20)
        with self.tenant():
            offering = SubjectOffering.objects.select_related('subject').get(pk=self.sub1)
            start = time.perf_counter()
            with CaptureQueriesContext(connection) as big:
                data = services.offering_attainment(offering)
            elapsed = time.perf_counter() - start
        self.assertEqual(data['students'], 60)
        self.assertEqual(data['questions'], 23)  # 3 from the small build, 20 from this one
        self.assertLess(elapsed, 1.0)
        self.assertEqual(len(big), len(small))
