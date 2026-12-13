"""Checks 1-10 of docs/IQAC_ACCEPTANCE.md: the IQAC coordinator.

World (main_app/tests/world.py): staff1 (CSE) teaches Maths sub1 to sec1 (batch1, reg1); staff2 (ECE) teaches Physics sub2 to
sec2 (batch2, reg2). staff1 becomes the IQAC member; staff2's class and batch are "another department".
"""
from django_tenants.utils import tenant_context

from main_app.tests.world import WorldTestCase

RULE = {'po-po_set': 'NBA_UG_ENGG_GAPC4', 'rule-target_mode': 'fixed', 'rule-threshold_pct': '55', 'rule-level3_pct': '70',
        'rule-level2_pct': '60', 'rule-level1_pct': '50', 'rule-absent_policy': 'exclude', 'rule-course_po_formula': 'weighted',
        'rule-po_target': '2'}


class IqacWorld(WorldTestCase):
    def setUp(self):
        super().setUp()
        from obe.models import Assessment, Question
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        with self.tenant():
            self.other_assessment = Assessment.objects.create(offering_id=self.sub2, name='Physics test 1', status='locked').pk
            self.other_question = Question.objects.create(assessment_id=self.other_assessment, label='Q1', max_marks=10, order=0).pk

    def tenant(self):
        return tenant_context(self.college_a)

    def make_member(self, *users):
        response = self.as_user(self.admin).post('/iqac/members/', {'member': [str(u.staff.pk) for u in users]})
        self.assertEqual(response.status_code, 302)


class MembersTests(IqacWorld):
    def test_01_the_admin_names_members_and_it_is_audited(self):
        from audit_trail.models import AuditLog
        from main_app.models import CustomUser
        left = self.make_user(self.college_a, 'left@a.in', '2', 'Left', 'Teacher')
        with self.tenant():
            CustomUser.objects.filter(pk=left.pk).update(is_active=False)
        page = self.as_user(self.admin).get('/iqac/members/')
        self.assertContains(page, 'Sita One')
        self.assertContains(page, 'Raj Two')
        self.assertNotContains(page, 'Left Teacher')
        self.make_member(self.staff1)
        with self.tenant():
            self.staff1.staff.refresh_from_db()
            entry = AuditLog.objects.filter(model_label='main_app.Staff', action='update').latest('id')
        self.assertTrue(self.staff1.staff.iqac_member)
        self.assertEqual((entry.actor_email, entry.object_pk), ('admin@a.in', str(self.staff1.staff.pk)))
        self.assertIn('iqac_member', entry.changes)
        for user in (self.staff1, self.staff2, self.principal, self.accounts, self.stud1):
            self.assertEqual(self.as_user(user).get('/iqac/members/').status_code, 403, user.email)
            self.assertEqual(self.as_user(user).post('/iqac/members/', {'member': []}).status_code, 403, user.email)

    def test_10_only_active_teachers_can_be_members_even_by_a_crafted_post(self):
        from main_app.models import Staff
        left = self.make_user(self.college_a, 'left@a.in', '2', 'Left', 'Teacher')
        with self.tenant():
            from main_app.models import CustomUser
            CustomUser.objects.filter(pk=left.pk).update(is_active=False)
        response = self.as_user(self.admin).post('/iqac/members/', {'member': [str(left.staff.pk), '99999', 'x', str(self.staff2.staff.pk)]})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            self.assertEqual(list(Staff.objects.filter(iqac_member=True).values_list('pk', flat=True)), [self.staff2.staff.pk])
        from iqac.services import is_member
        with self.tenant():
            self.principal.refresh_from_db()
            self.assertFalse(is_member(self.principal))


class RightsTests(IqacWorld):
    def test_02_naac(self):
        from audit_trail.models import AuditLog
        from naac.models import YearFigure
        plain = self.as_user(self.staff1)
        for path in ('/naac/', '/naac/export/'):
            self.assertEqual(plain.get(path).status_code, 403, path)
        self.assertEqual(plain.post('/naac/figures/', {'sanctioned_seats': '60'}).status_code, 403)
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        self.assertContains(member.get('/naac/'), 'Save figures')
        self.assertEqual(member.get('/naac/export/').status_code, 200)
        year = member.get('/naac/').context['year']
        response = member.post('/naac/figures/', {'year': str(year.first), 'sanctioned_seats': '60', 'sanctioned_posts': '',
                                                  'phd_teachers': '', 'teaching_years': ''})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            self.assertEqual(YearFigure.objects.get().updated_by_id, self.staff1.pk)
            self.assertEqual(AuditLog.objects.filter(model_label='naac.DataPack').latest('id').actor_email, 'staff1@a.in')
            self.assertEqual(AuditLog.objects.filter(model_label='naac.YearFigure').latest('id').actor_email, 'staff1@a.in')
        self.assertEqual(self.as_user(self.staff2).get('/naac/').status_code, 403)

    def test_03_co_po_reading_of_the_whole_college(self):
        paths = ('/obe/offering/%d/' % self.sub2, '/obe/offering/%d/export/' % self.sub2, '/obe/batch/%d/' % self.batch2,
                 '/obe/batch/%d/export/' % self.batch2)
        for path in paths:
            self.assertEqual(self.as_user(self.staff1).get(path).status_code, 403, path)
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        for path in paths:
            self.assertEqual(member.get(path).status_code, 200, path)
        home = member.get('/obe/')
        self.assertContains(home, 'id="iqac-co-po"')
        self.assertContains(home, 'data-offering="%d"' % self.sub2)
        self.assertContains(home, 'data-batch="%d"' % self.batch2)
        self.assertNotContains(member.get('/obe/offering/%d/' % self.sub2), 'Save a snapshot')

    def test_04_the_attainment_rule(self):
        from obe.models import AttainmentRule
        self.assertEqual(self.as_user(self.staff1).post('/obe/regulation/%d/' % self.reg2, RULE).status_code, 403)
        self.assertEqual(self.as_user(self.staff1).get('/obe/regulation/%d/' % self.reg2).status_code, 403)
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        self.assertEqual(member.get('/obe/regulation/%d/' % self.reg2).status_code, 200)
        self.assertEqual(member.post('/obe/regulation/%d/' % self.reg2, RULE).status_code, 302)
        with self.tenant():
            rule = AttainmentRule.objects.filter(regulation_id=self.reg2).latest('version')
        self.assertEqual((rule.version, rule.created_by_id, str(rule.threshold_pct)), (1, self.staff1.pk, '55.00'))

    def test_05_never_writing_another_teachers_marks(self):
        from obe.models import Assessment, Mark
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        a, q = self.other_assessment, self.other_question
        stud3 = self.stud_ids['stud3@a.in']
        for method, path, data in (
                ('get', '/obe/assessment/%d/' % a, None), ('get', '/obe/assessment/%d/marks/' % a, None),
                ('post', '/obe/assessment/%d/marks/' % a, {'m-%d-%d' % (stud3, q): '9', 'reason': 'IQAC fixing it'}),
                ('post', '/obe/assessment/%d/lock/' % a, {}), ('post', '/obe/assessment/%d/unlock/' % a, {}),
                ('post', '/obe/offering/%d/snapshot/' % self.sub2, {}), ('get', '/obe/offering/%d/assessment/new/' % self.sub2, None),
                ('post', '/obe/question/%d/delete/' % q, {}), ('get', '/obe/programme/%d/psos/' % self.prog2, None)):
            response = getattr(member, method)(path, data) if data is not None else getattr(member, method)(path)
            self.assertEqual(response.status_code, 403, (method, path))
        with self.tenant():
            self.assertFalse(Mark.objects.exists())
            self.assertEqual(Assessment.objects.get(pk=a).status, 'locked')

    def test_06_nothing_else_opens(self):
        stud3 = self.stud_ids['stud3@a.in']  # taught by staff2, not by staff1
        paths = ('/students/%d/' % stud3, '/fees/', '/certificates/', '/import/', '/messaging/', '/dashboard/',
                 '/management/users/', '/iqac/members/', '/structure/')
        before = {path: self.as_user(self.staff1).get(path).status_code for path in paths}
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        for path in paths:
            self.assertEqual(member.get(path).status_code, before[path], path)
            self.assertNotEqual(before[path], 200, path)

    def test_07_unticking_takes_it_all_away(self):
        self.make_member(self.staff1)
        member = self.as_user(self.staff1)
        self.assertEqual(member.get('/naac/').status_code, 200)
        self.make_member()  # nobody ticked
        for path in ('/naac/', '/obe/offering/%d/' % self.sub2, '/obe/batch/%d/' % self.batch2, '/obe/regulation/%d/' % self.reg2):
            self.assertEqual(member.get(path).status_code, 403, path)
        self.assertNotContains(member.get('/obe/'), 'id="iqac-co-po"')

    def test_08_menu(self):
        self.make_member(self.staff1)
        self.assertContains(self.as_user(self.staff1).get('/obe/'), 'id="nav-iqac"')
        self.assertNotContains(self.as_user(self.staff2).get('/obe/'), 'id="nav-iqac"')
        self.assertContains(self.as_user(self.admin).get('/obe/'), 'id="nav-iqac-members"')
        self.assertNotContains(self.as_user(self.staff1).get('/obe/'), 'id="nav-iqac-members"')

    def test_09_college_b_is_not_affected(self):
        from iqac.services import is_member
        self.make_member(self.staff1)
        teacher_b = self.make_user(self.college_b, 'staff1@b.in', '2', 'Bee', 'Teacher')
        with tenant_context(self.college_b):
            self.assertFalse(is_member(teacher_b))
        self.assertEqual(self.client_for(self.college_b, teacher_b).get('/naac/').status_code, 403)


class StaleTickTests(IqacWorld):
    def test_a_ticked_teacher_who_is_deactivated_or_changes_role_is_no_member(self):
        from iqac.services import is_member
        from main_app.models import CustomUser
        self.make_member(self.staff1)
        with self.tenant():
            user = CustomUser.objects.get(pk=self.staff1.pk)
            self.assertTrue(is_member(user))
            for change in ({'is_active': False}, {'user_type': CustomUser.MANAGEMENT}):
                CustomUser.objects.filter(pk=user.pk).update(**change)
                self.assertFalse(is_member(CustomUser.objects.get(pk=user.pk)), change)
                CustomUser.objects.filter(pk=user.pk).update(is_active=True, user_type=CustomUser.STAFF)
