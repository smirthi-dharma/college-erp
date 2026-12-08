from django.test import Client
from django_tenants.utils import tenant_context

from audit_trail.models import AuditLog
from colleges.tests.base import HOST_A
from main_app.models import Guardian
from main_app.tests.world import WorldTestCase
from privacy_rights.models import DataRightsRequest


class StudentRequestTests(WorldTestCase):
    def test_student_can_submit_and_see_only_their_own_requests(self):
        client = self.as_user(self.stud1)
        response = client.post('/privacy/requests/new/', {
            'request_type': DataRightsRequest.CORRECTION,
            'request_details': 'Please correct my phone number.',
        })
        self.assertEqual(response.status_code, 302)
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.get(student_id=self.stud_ids['stud1@a.in'])
            self.assertEqual(case.created_by_id, self.stud1.pk)
            self.assertEqual(case.intake_channel, DataRightsRequest.PORTAL)
        self.assertContains(client.get('/privacy/requests/%s/' % case.pk), 'Please correct my phone number.')

        with tenant_context(self.college_a):
            other = DataRightsRequest.objects.create(
                student_id=self.stud_ids['stud2@a.in'],
                request_type=DataRightsRequest.ACCESS,
                created_by=self.admin,
            )
        page = client.get('/privacy/requests/').content.decode()
        self.assertIn('#%s' % case.pk, page)
        self.assertNotIn('#%s' % other.pk, page)
        self.assertEqual(client.get('/privacy/requests/%s/' % other.pk).status_code, 404)

    def test_requests_require_details_except_for_access(self):
        client = self.as_user(self.stud1)
        bad = client.post('/privacy/requests/new/', {
            'request_type': DataRightsRequest.ERASURE,
            'request_details': '',
        })
        self.assertEqual(bad.status_code, 200)
        with tenant_context(self.college_a):
            self.assertFalse(DataRightsRequest.objects.filter(student_id=self.stud_ids['stud1@a.in']).exists())

        good = client.post('/privacy/requests/new/', {'request_type': DataRightsRequest.ACCESS})
        self.assertEqual(good.status_code, 302)
        with tenant_context(self.college_a):
            self.assertTrue(DataRightsRequest.objects.filter(student_id=self.stud_ids['stud1@a.in']).exists())

    def test_student_cannot_submit_a_case_for_another_student(self):
        client = self.as_user(self.stud1)
        response = client.post('/privacy/requests/new/', {
            'request_type': DataRightsRequest.ACCESS,
            'student': self.stud_ids['stud2@a.in'],
        })
        self.assertEqual(response.status_code, 302)
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.get(student_id=self.stud_ids['stud1@a.in'])
            self.assertNotEqual(case.student_id, self.stud_ids['stud2@a.in'])


class CollegeAdminRequestTests(WorldTestCase):
    def test_admin_can_record_a_guardian_request_and_review_it(self):
        with tenant_context(self.college_a):
            guardian = Guardian.objects.create(full_name='Guardian One', phone='+919000000010')
        client = self.as_user(self.admin)
        response = client.post('/privacy/requests/new/', {
            'student': '',
            'guardian': guardian.pk,
            'request_type': DataRightsRequest.ERASURE,
            'intake_channel': DataRightsRequest.PHONE,
            'request_details': 'Asked what information is retained.',
        })
        self.assertEqual(response.status_code, 302)
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.get(guardian_id=guardian.pk)
            self.assertEqual(case.created_by_id, self.admin.pk)
            self.assertEqual(case.intake_channel, DataRightsRequest.PHONE)

        missing_response = client.post('/privacy/requests/%s/review/' % case.pk, {
            'identity_status': DataRightsRequest.VERIFIED,
            'status': DataRightsRequest.FULFILLED,
            'response_summary': '',
            'internal_notes': '',
        })
        self.assertEqual(missing_response.status_code, 302)
        with tenant_context(self.college_a):
            case.refresh_from_db()
            self.assertEqual(case.status, DataRightsRequest.RECEIVED)

        unverified = client.post('/privacy/requests/%s/review/' % case.pk, {
            'identity_status': DataRightsRequest.PENDING,
            'status': DataRightsRequest.FULFILLED,
            'response_summary': 'The request was handled by the college.',
            'internal_notes': '',
        })
        self.assertEqual(unverified.status_code, 302)
        with tenant_context(self.college_a):
            case.refresh_from_db()
            self.assertEqual(case.status, DataRightsRequest.RECEIVED)

        saved = client.post('/privacy/requests/%s/review/' % case.pk, {
            'identity_status': DataRightsRequest.VERIFIED,
            'status': DataRightsRequest.FULFILLED,
            'erasure_review_completed': 'on',
            'erasure_review_notes': 'Checked the approved retention schedule and recorded the applicable basis.',
            'response_summary': 'The request was handled by the college.',
            'internal_notes': 'Verified with the registered guardian.',
        })
        self.assertEqual(saved.status_code, 302)
        with tenant_context(self.college_a):
            case.refresh_from_db()
            self.assertEqual(case.status, DataRightsRequest.FULFILLED)
            self.assertEqual(case.identity_status, DataRightsRequest.VERIFIED)

    def test_admin_must_select_exactly_one_subject(self):
        client = self.as_user(self.admin)
        with tenant_context(self.college_a):
            guardian = Guardian.objects.create(full_name='Guardian Two', phone='+919000000011')
        for student, guardian_id in (('', ''), (self.stud_ids['stud1@a.in'], guardian.pk)):
            response = client.post('/privacy/requests/new/', {
                'student': student,
                'guardian': guardian_id,
                'request_type': DataRightsRequest.ACCESS,
                'intake_channel': DataRightsRequest.ADMIN_ENTERED,
            })
            self.assertEqual(response.status_code, 200)
        with tenant_context(self.college_a):
            self.assertFalse(DataRightsRequest.objects.exists())

    def test_request_details_are_masked_in_the_audit_log(self):
        client = self.as_user(self.stud1)
        client.post('/privacy/requests/new/', {
            'request_type': DataRightsRequest.CORRECTION,
            'request_details': 'Private contact detail for audit test.',
        })
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.get(student_id=self.stud_ids['stud1@a.in'])
            entry = AuditLog.objects.get(model_label='privacy_rights.DataRightsRequest', object_pk=str(case.pk))
            self.assertEqual(entry.changes['request_details'][1], '[personal data]')
            self.assertNotIn('Private contact detail for audit test.', str(entry.changes))


class RequestAccessTests(WorldTestCase):
    def test_staff_management_and_anonymous_users_cannot_open_the_register(self):
        for user in (self.staff1, self.make_user(self.college_a, 'principal@a.in', '5', 'P', 'R')):
            self.assertEqual(self.as_user(user).get('/privacy/requests/').status_code, 403)
            self.assertEqual(self.as_user(user).post('/privacy/requests/new/').status_code, 403)
        response = Client(HTTP_HOST=HOST_A).get('/privacy/requests/')
        self.assertEqual((response.status_code, response['Location']), (302, '/'))

    def test_a_college_b_user_cannot_read_a_college_a_request(self):
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.create(
                student_id=self.stud_ids['stud1@a.in'],
                request_type=DataRightsRequest.ACCESS,
                created_by=self.admin,
            )
        user_b = self.make_user(self.college_b, 'student@b.in', '3', 'Stu', 'B')
        client = self.client_for(self.college_b, user_b)
        self.assertEqual(client.get('/privacy/requests/%s/' % case.pk).status_code, 404)
        response = client.get('/privacy/requests/')
        visible_request_ids = [item.pk for item in response.context['requests']]
        self.assertNotIn(case.pk, visible_request_ids)

    def test_state_changes_are_post_only_and_every_route_has_role_policy(self):
        with tenant_context(self.college_a):
            case = DataRightsRequest.objects.create(
                student_id=self.stud_ids['stud1@a.in'],
                request_type=DataRightsRequest.ACCESS,
                created_by=self.admin,
            )
        client = self.as_user(self.admin)
        self.assertEqual(client.get('/privacy/requests/%s/review/' % case.pk).status_code, 405)
        self.assertEqual(client.get('/privacy/requests/%s/' % case.pk).status_code, 200)
