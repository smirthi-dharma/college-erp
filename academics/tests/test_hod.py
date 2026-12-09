"""Head of department (docs/HOD_ACCEPTANCE.md, checks 1-8).

World (main_app/tests/world.py): dept1 CSE (programme C1, batch1, sec1: stud1, stud2; sub1 Maths taught by staff1) and
dept2 ECE (programme C2, batch2, sec2: stud3; sub2 Physics taught by staff2). Here staff2 becomes head of CSE, so the head
teaches a class (stud3) in another department, and stud4 joins a new ECE section that staff2 does not teach.
"""
import io
import re

from django_tenants.utils import tenant_context
from openpyxl import load_workbook

from attendance.tests.base import TODAY, AttendanceTestBase


class HodWorld(AttendanceTestBase):
    def setUp(self):
        super().setUp()
        from academics.models import Section
        self.stud4 = self.make_user(self.college_a, 'stud4@a.in', '3', 'Stu', 'Four')
        with self.tenant():
            self.sec3 = Section.objects.create(batch_id=self.batch2, name='B').pk
            self.stud4.student.section_id = self.sec3
            self.stud4.student.save()
        self.set_head(self.dept1, self.staff2)
        self.head = self.as_user(self.staff2)

    def tenant(self):
        return tenant_context(self.college_a)

    def set_head(self, department, user):
        """Through the college admin's own page, as in real use."""
        from academics.models import Department
        with self.tenant():
            d = Department.objects.get(pk=department)
        data = {'name': d.name, 'code': d.code, 'head': user.staff.pk if user else ''}
        return self.as_user(self.admin).post('/structure/departments/%d/edit/' % department, data)

    def head_of(self, department):
        from academics.models import Department
        with self.tenant():
            return Department.objects.get(pk=department).head_id


class HeadSetupTests(HodWorld):
    def test_check_1_the_admin_sets_and_changes_the_head_once_per_teacher_audited_admin_only(self):
        from audit_trail.models import AuditLog
        self.assertEqual(self.head_of(self.dept1), self.staff2.staff.pk)
        r = self.set_head(self.dept2, self.staff2)  # a teacher heads at most one department
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.head_of(self.dept2))
        self.set_head(self.dept1, self.staff1)
        self.assertEqual(self.head_of(self.dept1), self.staff1.staff.pk)
        with self.tenant():
            changes = [e.changes for e in AuditLog.objects.filter(model_label='academics.Department').order_by('id')]
        self.assertIn({'head_id': [None, str(self.staff2.staff.pk)]}, changes)
        self.assertIn({'head_id': [str(self.staff2.staff.pk), str(self.staff1.staff.pk)]}, changes)
        self.as_user(self.staff1).post('/structure/departments/%d/edit/' % self.dept2,
                                       {'name': 'ECE', 'code': 'ECE', 'head': self.staff1.staff.pk})  # not the admin
        self.assertIsNone(self.head_of(self.dept2))
        gone = self.make_user(self.college_a, 'gone@a.in', '2', 'Old', 'Teacher')
        with self.tenant():
            gone.is_active = False
            gone.save()
        page = self.as_user(self.admin).get('/structure/departments/%d/edit/' % self.dept1).content.decode()
        self.assertIn('Raj Two', page)
        self.assertNotIn('Old Teacher', page)  # only active teachers are offered

    def test_check_2_the_department_page_for_the_head_only(self):
        self.take(self.staff1, self.sub1, {self.student_pk(self.stud2): 'absent'})
        page = self.head.get('/department/')
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertRegex(html, r'data-section="%d"><td>[^<]*</td><td>2</td><td>1 of 1</td>' % self.sec1)
        self.assertIn('data-offering="%d"' % self.sub1, html)
        self.assertNotIn('data-offering="%d"' % self.sub2, html)  # their own Physics class is in another department
        self.assertNotIn('data-section="%d"' % self.sec2, html)
        self.assertEqual(self.as_user(self.staff1).get('/department/').status_code, 403)
        for user in (self.admin, self.stud1):
            self.assertEqual(self.as_user(user).get('/department/').status_code, 403)
        self.set_head(self.dept1, None)
        self.assertEqual(self.as_user(self.staff2).get('/department/').status_code, 403)

    def test_the_department_page_counts_shortage_and_on_duty(self):
        import datetime
        self.add_history(self.stud1.student, self.sub1, present=60, absent=39, start=datetime.date(2026, 2, 1))  # inside the term
        self.take(self.staff1, self.sub1, {self.student_pk(self.stud2): 'on_duty'})
        html = self.head.get('/department/').content.decode()
        self.assertIn('<strong>2</strong> students in shortage', html)
        self.assertIn('<strong>1</strong> on-duty mark to review', html)
        self.assertRegex(html, re.compile(r'data-section="%d">.*?<td>2</td><td>0</td></tr>' % self.sec1, re.S))  # stud2: 0 of 1 in the world


class HeadScopeTests(HodWorld):
    def test_check_3_student_360_teacher_view_for_the_department_refused_elsewhere(self):
        from student360.models import StudentAccessLog
        stud1 = self.stud_ids['stud1@a.in']
        with self.tenant():
            self.stud1.student.date_of_birth = '2007-03-04'
            self.stud1.student.save()
        page = self.head.get('/students/%d/' % stud1)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, '2007')  # teacher view: no date of birth
        self.assertEqual(self.head.get('/students/%d/' % self.stud_ids['stud3@a.in']).status_code, 200)  # own class
        with self.tenant():
            stud4 = self.stud4.student.pk
        self.assertEqual(self.head.get('/students/%d/' % stud4).status_code, 403)
        with self.tenant():
            outcomes = list(StudentAccessLog.objects.filter(viewer_id=self.staff2.pk).order_by('id').values_list('student_id', 'outcome'))
        self.assertEqual(outcomes[0][0], stud1)
        self.assertEqual(outcomes[-1][0], stud4)
        self.assertEqual(outcomes[-1][1], 'refused')
        listing = self.head.get('/students/').content.decode()
        self.assertIn('One, Stu', listing)
        self.assertIn('Three, Stu', listing)
        self.assertNotIn('Four, Stu', listing)
        # a plain teacher still sees only their own students
        self.assertEqual(self.as_user(self.staff1).get('/students/%d/' % self.stud_ids['stud3@a.in']).status_code, 403)

    def test_check_4_shortage_report_and_excel_for_the_department_only(self):
        self.add_history(self.stud1.student, self.sub1, present=60, absent=39)
        self.add_history(self.stud3.student, self.sub2, present=60, absent=39)
        page = self.head.get('/attendance/shortage/')
        self.assertContains(page, 'Maths')
        self.assertNotContains(page, 'Physics')
        xlsx = self.head.get('/attendance/shortage/?format=xlsx')
        names = [row[1] for row in load_workbook(io.BytesIO(xlsx.content)).active.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(sorted(names), ['One, Stu', 'Two, Stu'])  # stud2 has 0 of 1 in the world; stud3 (ECE) is left out
        self.assertEqual(self.head.get('/attendance/shortage/?section=%d' % self.sec2).status_code, 403)
        self.assertEqual(self.head.get('/attendance/shortage/?offering=%d' % self.sub2).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).get('/attendance/shortage/').status_code, 403)
        self.assertContains(self.as_user(self.admin).get('/attendance/shortage/'), 'Physics')  # admin unchanged

    def test_check_5_on_duty_review_for_department_classes(self):
        from audit_trail.models import AuditLog
        from main_app.models import AttendanceReport
        self.take(self.staff1, self.sub1, {self.student_pk(self.stud1): 'on_duty'})
        self.take(self.staff2, self.sub2, {self.student_pk(self.stud3): 'on_duty'})
        with self.tenant():
            mine = AttendanceReport.objects.get(attendance__offering_id=self.sub1, attendance__date=TODAY, student=self.stud1.student).pk
            other = AttendanceReport.objects.get(attendance__offering_id=self.sub2, attendance__date=TODAY, student=self.stud3.student).pk
        page = self.head.get('/attendance/on-duty/').content.decode()
        self.assertIn('/attendance/on-duty/%d/' % mine, page)
        self.assertNotIn('/attendance/on-duty/%d/' % other, page)
        self.assertEqual(self.head.post('/attendance/on-duty/%d/' % other, {'decision': 'approve'}).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).post('/attendance/on-duty/%d/' % mine, {'decision': 'approve'}).status_code, 403)
        self.head.post('/attendance/on-duty/%d/' % mine, {'decision': 'reject'})
        with self.tenant():
            self.assertEqual(AttendanceReport.objects.get(pk=other).needs_review, True)
            report = AttendanceReport.objects.get(pk=mine)
            self.assertEqual((report.status, report.needs_review), ('absent', False))
            entry = AuditLog.objects.filter(model_label='main_app.AttendanceReport', object_pk=str(mine)).latest('id')
        self.assertEqual((entry.action, entry.actor_email), ('update', 'staff2@a.in'))
        from django.core.exceptions import PermissionDenied

        from attendance import services
        with self.tenant(), self.assertRaises(PermissionDenied):  # the rule lives in the service, not only the page
            services.review_on_duty(self.staff2, AttendanceReport.objects.get(pk=other), approve=True)


class HeadCoPoTests(HodWorld):
    def setUp(self):
        super().setUp()
        from obe.models import Assessment, CourseOutcome
        with self.tenant():
            self.co1 = CourseOutcome.objects.create(subject_id=self.subject1, code='CO1', statement='Solve', order=1).pk
            self.co_other = CourseOutcome.objects.create(subject_id=self.subject2, code='CO1', statement='Measure', order=1).pk
            self.assessment = Assessment.objects.create(offering_id=self.sub1, name='Internal 1').pk

    def cos(self, subject):
        from obe.models import CourseOutcome
        with self.tenant():
            return list(CourseOutcome.objects.filter(subject_id=subject).values_list('code', flat=True))

    def test_check_6_edits_cos_and_map_of_department_subjects_only(self):
        from obe.models import CoPoMap, ProgrammeOutcome
        page = self.head.get('/obe/subject/%d/' % self.subject1)
        self.assertContains(page, 'Add a CO')
        self.head.post('/obe/subject/%d/' % self.subject1, {'co-code': 'CO2', 'co-statement': 'Prove', 'co-bloom_level': 'L3'})
        self.assertEqual(self.cos(self.subject1), ['CO1', 'CO2'])
        with self.tenant():
            po1 = ProgrammeOutcome.objects.get(po_set='NBA_UG_ENGG_GAPC4', code='PO1').pk
        self.head.post('/obe/subject/%d/' % self.subject1, {'save_map': '1', 'm_%d_%d' % (self.co1, po1): '3'})
        with self.tenant():
            self.assertEqual(CoPoMap.objects.get(course_outcome_id=self.co1).strength, 3)
        # Physics is in ECE: the head teaches it, so they may read its COs, but not edit them
        page = self.head.get('/obe/subject/%d/' % self.subject2)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Add a CO')
        self.assertEqual(self.head.post('/obe/subject/%d/' % self.subject2, {'co-code': 'CO9', 'co-statement': 'x', 'co-bloom_level': 'L1'}).status_code, 403)
        self.assertEqual(self.head.post('/obe/co/%d/delete/' % self.co_other).status_code, 403)
        self.assertEqual(self.cos(self.subject2), ['CO1'])
        self.assertEqual(self.as_user(self.staff1).post('/obe/co/%d/delete/' % self.co1).status_code, 403)
        self.head.post('/obe/co/%d/delete/' % self.co1)
        self.assertEqual(self.cos(self.subject1), ['CO2'])
        self.set_head(self.dept1, None)
        self.assertEqual(self.as_user(self.staff2).get('/obe/subject/%d/' % self.subject1).status_code, 403)

    def test_check_6_reads_department_attainment_but_never_writes_another_teachers_class(self):
        from obe.models import Assessment
        page = self.head.get('/obe/offering/%d/' % self.sub1)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Add an assessment')
        self.assertNotContains(page, 'Save snapshot')
        self.assertEqual(self.head.get('/obe/offering/%d/export/' % self.sub1).status_code, 200)
        before = self.snapshot()
        refused = [
            self.head.get('/obe/offering/%d/assessment/new/' % self.sub1),
            self.head.post('/obe/offering/%d/assessment/new/' % self.sub1, {'name': 'Sneaky', 'kind': 'test'}),
            self.head.post('/obe/offering/%d/snapshot/' % self.sub1),
            self.head.get('/obe/assessment/%d/' % self.assessment),
            self.head.get('/obe/assessment/%d/marks/' % self.assessment),
            self.head.post('/obe/assessment/%d/marks/' % self.assessment, {}),
            self.head.post('/obe/assessment/%d/lock/' % self.assessment),
            self.head.post('/obe/assessment/%d/unlock/' % self.assessment, {'reason': 'x'}),
        ]
        self.assertEqual([r.status_code for r in refused], [403] * len(refused))
        self.assertEqual(self.snapshot(), before)
        with self.tenant():
            self.assertEqual(list(Assessment.objects.values_list('name', 'status')), [('Internal 1', Assessment.DRAFT)])
            from obe.models import AttainmentSnapshot
            self.assertFalse(AttainmentSnapshot.objects.exists())
        # their own class keeps every teacher right
        own = self.head.get('/obe/offering/%d/' % self.sub2)
        self.assertContains(own, 'Add an assessment')
        # out of department and not theirs: refused
        with self.tenant():
            from academics.models import SubjectOffering
            other = SubjectOffering.objects.create(subject_id=self.subject2, section_id=self.sec3, term_id=self.term, faculty=self.staff1.staff).pk
        self.assertEqual(self.head.get('/obe/offering/%d/' % other).status_code, 403)

    def test_check_6_batch_attainment_for_department_batches_only(self):
        self.assertEqual(self.head.get('/obe/batch/%d/' % self.batch1).status_code, 200)
        self.assertEqual(self.head.get('/obe/batch/%d/export/' % self.batch1).status_code, 200)
        self.assertEqual(self.head.get('/obe/batch/%d/' % self.batch2).status_code, 403)
        self.assertEqual(self.head.get('/obe/batch/%d/export/' % self.batch2).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).get('/obe/batch/%d/' % self.batch1).status_code, 403)
        home = self.head.get('/obe/').content.decode()
        self.assertIn('data-batch="%d"' % self.batch1, home)
        self.assertIn('data-offering="%d"' % self.sub1, home)
        self.assertIn('data-subject="%d"' % self.subject1, home)
        self.assertNotIn('data-batch="%d"' % self.batch2, home)
        self.assertNotIn('department-co-po', self.as_user(self.staff1).get('/obe/').content.decode())


class HeadSidebarAndTenancyTests(HodWorld):
    def test_check_7_sidebar_section_for_heads_only(self):
        self.assertContains(self.head.get('/attendance/'), 'id="nav-my-department"')
        self.assertNotContains(self.as_user(self.staff1).get('/attendance/'), 'id="nav-my-department"')
        self.assertNotContains(self.as_user(self.admin).get('/attendance/shortage/'), 'id="nav-my-department"')

    def test_check_8_college_b_never_sees_college_a_heads(self):
        admin_b = self.make_user(self.college_b, 'admin@b.in', '1', 'Bea', 'Admin')
        client_b = self.client_for_college_b(admin_b)
        page = client_b.get('/structure/departments/').content.decode()
        self.assertNotIn('CSE', page)
        self.assertNotIn('Raj Two', page)
        teacher_b = self.make_user(self.college_b, 'teacher@b.in', '2', 'Tee', 'Bee')
        self.assertEqual(self.client_for_college_b(teacher_b).get('/department/').status_code, 403)
        self.assertEqual(client_b.post('/structure/departments/%d/edit/' % self.dept1,
                                       {'name': 'X', 'code': 'X', 'head': self.staff2.staff.pk}).status_code, 404)
        self.assertEqual(self.head_of(self.dept1), self.staff2.staff.pk)

    def client_for_college_b(self, user):
        from django.test import Client

        from colleges.tests.base import EMAIL_BACKEND, HOST_B
        client = Client(HTTP_HOST=HOST_B)
        with tenant_context(self.college_b):
            client.force_login(user, backend=EMAIL_BACKEND)
        return client
