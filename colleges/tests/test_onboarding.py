"""College onboarding (docs/ONBOARDING_ACCEPTANCE.md, checks 1-8)."""
import re

from django.contrib.auth.tokens import default_token_generator
from django.db import connection
from django.test import Client, override_settings
from django_tenants.utils import tenant_context

from audit_trail.models import AuditLog
from colleges.models import College, Domain
from colleges.tests.base import HOST_A, HOST_B, PASSWORD
from main_app.tests.test_admin_2fa import ADMIN, OPS, AdminTestBase, token

NEW_HOST = 'svce.testserver'
FORM = {'name': 'Sri Venkateswara College', 'code': 'svce', 'first_name': 'Lakshmi', 'last_name': 'Admin',
        'email': 'Principal.Office@svce.example'}


@override_settings(COLLEGE_BASE_DOMAIN='testserver', PLATFORM_ADMIN_EMAILS=[OPS])
class OnboardingBase(AdminTestBase):
    def ops_client(self):
        return self.login(code=token(self.device))

    def onboard(self, client=None, **changes):
        client = client or self.ops_client()
        return client.post(ADMIN + 'colleges/onboard/', dict(FORM, **changes))

    def new_college(self):
        connection.set_schema_to_public()
        return College.objects.filter(schema_name='svce').first()

    def link_in(self, response):
        match = re.search(r'value="(http://[^"]+/set-password/[^"]+)"', response.content.decode())
        self.assertIsNotNone(match, 'the result page shows the link')
        return match.group(1)


class CreateTests(OnboardingBase):
    def test_check_1_6_8_a_platform_admin_creates_a_college_and_its_first_admin_sets_a_password(self):
        ops = self.ops_client()
        response = self.onboard(ops)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'svce.testserver')
        college = self.new_college()
        self.assertEqual((college.name, college.onboarded_by, college.get_primary_domain().domain),
                         ('Sri Venkateswara College', OPS, NEW_HOST))
        link = self.link_in(response)
        self.assertTrue(link.startswith('http://svce.testserver/set-password/'))
        with tenant_context(college):
            from main_app.models import CustomUser, Student
            from obe.models import ProgrammeOutcome
            admin = CustomUser.objects.get()
            self.assertEqual((admin.email, admin.user_type, admin.has_usable_password()), ('principal.office@svce.example', '1', False))
            self.assertEqual(Student.objects.count(), 0)  # check 6: starts empty
            self.assertEqual(ProgrammeOutcome.objects.filter(po_set='NBA_UG_ENGG_GAPC4').count(), 11)
            entry = AuditLog.objects.get(model_label='colleges.College')
            self.assertEqual((entry.action, entry.actor_email), ('create', OPS))  # check 8
        # check 4: the link sets the password once, then the admin logs in at the new address
        visitor = Client(HTTP_HOST=NEW_HOST)
        path = link.split('testserver', 1)[1]
        self.assertContains(visitor.get(path), 'Set your password')
        weak = visitor.post(path, {'new_password1': '12345678', 'new_password2': '12345678'})
        self.assertEqual(weak.status_code, 200)
        self.assertEqual(visitor.post(path, {'new_password1': PASSWORD, 'new_password2': PASSWORD}).status_code, 302)
        self.assertEqual(visitor.get(path).status_code, 400)  # spent
        login = visitor.post('/doLogin/', {'email': 'principal.office@svce.example', 'password': PASSWORD})
        self.assertEqual(login.status_code, 302)
        self.assertEqual(visitor.get('/admin/home/').status_code, 200)
        self.assertContains(visitor.get('/setup/'), '0 of 7')
        # the request that created the college still ran in the platform admin's own college
        self.assertContains(ops.get(ADMIN + 'colleges/'), 'Sri Venkateswara College')

    def test_check_3_bad_reserved_or_taken_codes_and_bad_emails_are_refused(self):
        client = self.ops_client()
        before = College.objects.count()
        for changes in ({'code': 'ab'}, {'code': 'SVCE'}, {'code': '1svce'}, {'code': 'sv-ce'}, {'code': 'www'}, {'code': 'pgdata'},
                        {'code': 'college_a'}, {'email': 'not-an-email'}, {'name': ''}, {'name': 'College A', 'code': 'other'}):
            response = self.onboard(client, **changes)
            self.assertEqual(response.status_code, 200, changes)
            self.assertNotContains(response, 'set-password', msg_prefix=str(changes))
            connection.set_schema_to_public()
            self.assertEqual(College.objects.count(), before, changes)
        Domain.objects.create(tenant=self.college_b, domain='taken.testserver', is_primary=False)
        self.assertContains(self.onboard(client, code='taken'), 'already in use')


class AccessTests(OnboardingBase):
    def test_check_2_without_the_code_or_as_a_college_user_the_pages_are_refused(self):
        for client in (self.login(code=''), self.as_user(self.admin), self.as_user(self.ops), Client(HTTP_HOST=HOST_A)):
            for path in ('colleges/', 'colleges/onboard/'):
                self.assertNotEqual(client.get(ADMIN + path).status_code, 200, path)
            self.onboard(client)
            self.assertIsNone(self.new_college())
        with override_settings(PLATFORM_ADMIN_EMAILS=[]):  # a superuser whose e-mail is not listed
            client = self.login(code=token(self.device, 1))
            self.assertNotEqual(client.get(ADMIN + 'colleges/').status_code, 200)

    def test_check_4_links_are_refused_when_altered_expired_or_from_another_college(self):
        with tenant_context(self.college_b):
            from main_app.models import CustomUser
            other = CustomUser.objects.create_user('b-admin@b.in', None, user_type=1)
            from django.utils.encoding import force_bytes
            from django.utils.http import urlsafe_base64_encode
            uid, tok = urlsafe_base64_encode(force_bytes(other.pk)), default_token_generator.make_token(other)
        good = Client(HTTP_HOST=HOST_B).get('/set-password/%s/%s/' % (uid, tok))
        self.assertEqual(good.status_code, 200)
        self.assertEqual(Client(HTTP_HOST=HOST_A).get('/set-password/%s/%s/' % (uid, tok)).status_code, 400)  # other college
        self.assertEqual(Client(HTTP_HOST=HOST_B).get('/set-password/%s/%sx/' % (uid, tok)).status_code, 400)  # altered
        self.assertEqual(Client(HTTP_HOST=HOST_B).get('/set-password/xyz/%s/' % tok).status_code, 400)
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):  # expired
            self.assertEqual(Client(HTTP_HOST=HOST_B).get('/set-password/%s/%s/' % (uid, tok)).status_code, 400)


class PauseTests(OnboardingBase):
    def test_check_5_a_paused_college_serves_nothing_but_its_webhooks_and_others_are_unaffected(self):
        client = self.ops_client()
        self.assertEqual(client.post(ADMIN + 'colleges/%d/pause/' % self.college_b.pk, {'reason': 'Subscription unpaid'}).status_code, 302)
        connection.set_schema_to_public()
        self.college_b.refresh_from_db()
        self.assertFalse(self.college_b.is_active)
        visitor = Client(HTTP_HOST=HOST_B)
        for path in ('/', '/admin/home/', '/doLogin/', '/obe/', '/set-password/a/b/'):
            response = visitor.get(path)
            self.assertEqual(response.status_code, 503, path)
            self.assertContains(response, 'is paused', status_code=503)
        self.assertNotEqual(visitor.post('/webhooks/whatsapp/', b'{}', content_type='application/json').status_code, 503)
        self.assertNotEqual(visitor.post('/fees/razorpay/webhook/', b'{}', content_type='application/json').status_code, 503)
        self.assertNotEqual(Client(HTTP_HOST=HOST_A).get('/').status_code, 503)  # College A unaffected
        with tenant_context(self.college_b):
            self.assertEqual(AuditLog.objects.filter(model_label='colleges.College', object_repr='College paused', actor_email=OPS).count(), 1)
        client.post(ADMIN + 'colleges/%d/resume/' % self.college_b.pk)
        self.assertEqual(Client(HTTP_HOST=HOST_B).get('/').status_code, 200)

    def test_pausing_needs_a_reason_and_a_post_and_never_pauses_your_own_college(self):
        client = self.ops_client()
        self.assertEqual(client.get(ADMIN + 'colleges/%d/pause/' % self.college_b.pk).status_code, 405)
        client.post(ADMIN + 'colleges/%d/pause/' % self.college_b.pk, {'reason': ''})
        client.post(ADMIN + 'colleges/%d/pause/' % self.college_a.pk, {'reason': 'oops'})
        connection.set_schema_to_public()
        self.assertEqual(College.objects.filter(is_active=False).count(), 0)

    def test_a_new_link_can_be_made_for_the_first_admin_and_is_audited(self):
        with tenant_context(self.college_b):
            from main_app.models import CustomUser
            CustomUser.objects.create_user('b-admin@b.in', None, user_type=1)
        response = self.ops_client().post(ADMIN + 'colleges/%d/link/' % self.college_b.pk)
        self.assertTrue(self.link_in(response).startswith('http://b.testserver/set-password/'))
        with tenant_context(self.college_b):
            self.assertTrue(AuditLog.objects.filter(object_repr__startswith='New set-password link', actor_email=OPS).exists())


class SetupChecklistTests(OnboardingBase):
    def test_check_7_steps_tick_from_the_data_and_only_the_college_admin_opens_it(self):
        page = self.as_user(self.admin).get('/setup/')
        done = dict(re.findall(r'data-step="(\d+)" data-done="(yes|no)"', page.content.decode()))
        # the world has programmes, sections, subjects, staff, students and offerings, but no fee structure
        self.assertEqual([done[str(n)] for n in range(1, 8)], ['yes'] * 6 + ['no'])
        self.assertContains(page, '6 of 7')
        from dashboard.setup import progress, steps
        with tenant_context(self.college_a):
            self.assertEqual(progress(), (sum(s.done for s in steps() if s.required), sum(s.required for s in steps())))
        self.assertContains(self.as_user(self.admin).get('/admin/home/'), 'id="setup-banner"')
        from fees.models import FeeStructure
        with tenant_context(self.college_a):
            FeeStructure.objects.create(name='C1', batch_id=self.batch1)
        self.assertContains(self.as_user(self.admin).get('/setup/'), '7 of 7')
        self.assertNotContains(self.as_user(self.admin).get('/admin/home/'), 'id="setup-banner"')
        for user in (self.staff1, self.stud1):
            self.assertEqual(self.as_user(user).get('/setup/').status_code, 403)


class PlanTests(OnboardingBase):
    """docs/INVITATIONS_ACCEPTANCE.md, check 8: plan and student cap set by the platform admin, audited in the college's log."""

    def test_plan_and_cap_on_onboarding_and_later_with_an_audit_entry(self):
        ops = self.ops_client()
        self.assertEqual(self.onboard(ops, plan='annual', student_cap='1500').status_code, 200)
        college = self.new_college()
        self.assertEqual((college.plan, college.student_cap), ('annual', 1500))
        r = ops.post(ADMIN + 'colleges/%d/plan/' % self.college_b.pk, {'plan': 'annual', 'student_cap': '300'})
        self.assertEqual(r.status_code, 302)
        connection.set_schema_to_public()
        b = College.objects.get(pk=self.college_b.pk)
        self.assertEqual((b.plan, b.student_cap), ('annual', 300))
        with tenant_context(b):
            entry = AuditLog.objects.get(model_label='colleges.College', object_repr='Plan and student cap changed')
        self.assertEqual((entry.actor_email, entry.changes), (OPS, {'plan': ['pilot', 'annual'], 'student_cap': [None, 300]}))
        ops.post(ADMIN + 'colleges/%d/plan/' % self.college_b.pk, {'plan': 'annual', 'student_cap': ''})  # empty: no cap
        connection.set_schema_to_public()
        self.assertIsNone(College.objects.get(pk=self.college_b.pk).student_cap)
        ops.post(ADMIN + 'colleges/%d/plan/' % self.college_b.pk, {'plan': 'gold', 'student_cap': '-3'})  # refused
        connection.set_schema_to_public()
        self.assertEqual(College.objects.get(pk=self.college_b.pk).plan, 'annual')
        self.assertContains(ops.get(ADMIN + 'colleges/'), 'active student')
        self.assertEqual(ops.get(ADMIN + 'colleges/%d/plan/' % self.college_b.pk).status_code, 405)
        # a college user never reaches it
        admin_b = self.make_user(self.college_b, 'cap@b.in', '1', 'Cap', 'Admin')
        self.client_for(self.college_b, admin_b).post(ADMIN + 'colleges/%d/plan/' % self.college_b.pk, {'plan': 'pilot', 'student_cap': '99999'})
        connection.set_schema_to_public()
        self.assertEqual(College.objects.get(pk=self.college_b.pk).plan, 'annual')
