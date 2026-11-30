"""Checks 3 (counter and student parts), 9, 17, 20, 21, 26, 27 through the pages: who may open what, the counter, reports."""
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context

from audit_trail.models import AuditLog
from colleges.tests.base import EMAIL_BACKEND, HOST_B
from fees.models import rupees
from main_app.tests.test_access_control import all_routes

from .base import RS, D, FeesWorld

DESK_PAGES = ['/fees/', '/fees/?q=Stu', '/fees/heads/', '/fees/structures/', '/fees/structures/add/', '/fees/concessions/',
              '/fees/cheques/', '/fees/reports/dues/', '/fees/reports/day/']
ADMIN_ONLY_POSTS = ['/fees/concessions/{c}/decide/', '/fees/receipts/{r}/cancel/', '/fees/students/{s}/waive/']
ADMIN_ONLY_GETS = ['/fees/settings/', '/fees/users/', '/fees/users/add/']


class AccessTests(FeesWorld):
    def setUp(self):
        super().setUp()
        self.charge()
        self.receipt = self.pay(self.s1, 1000)
        self.concession = self.give_concession(self.s2, approve=False, kind='percent', percent=10)
        self.ids = {'c': self.concession.pk, 'r': self.receipt.pk, 's': self.s1.pk}

    def test_accounts_and_the_college_admin_can_open_the_desk(self):
        for user in (self.accounts, self.admin):
            client = self.as_user(user)
            for path in DESK_PAGES + ['/fees/students/%d/' % self.s1.pk, '/fees/structures/%d/' % self.structure.pk,
                                      '/fees/receipts/%d/' % self.receipt.pk]:
                self.assertEqual(client.get(path).status_code, 200, (user.email, path))

    def test_only_the_college_admin_approves_cancels_waives_and_manages_settings(self):
        client = self.as_user(self.accounts)
        before = self.snapshot()
        for path in ADMIN_ONLY_POSTS:
            self.assertEqual(client.post(path.format(**self.ids), {'approve': '1', 'note': 'x', 'amount': '1'}).status_code, 403, path)
        for path in ADMIN_ONLY_GETS:
            self.assertEqual(client.get(path).status_code, 403, path)
        self.assertEqual(self.snapshot(), before)
        with self.tenant():
            self.concession.refresh_from_db()
            self.assertEqual(self.concession.status, 'requested')
        admin = self.as_user(self.admin)
        self.assertEqual(admin.post('/fees/concessions/%d/decide/' % self.concession.pk, {'approve': '1'}).status_code, 302)
        with self.tenant():
            self.concession.refresh_from_db()
            self.assertEqual(self.concession.status, 'approved')

    def test_teachers_and_students_cannot_use_the_desk(self):
        for user in (self.staff1, self.stud1):
            client = self.as_user(user)
            for path in DESK_PAGES + ['/fees/students/%d/' % self.s1.pk]:
                self.assertEqual(client.get(path).status_code, 403, (user.email, path))
            self.assertEqual(client.post('/fees/students/%d/pay/' % self.s1.pk, {'pay-amount': '1', 'pay-mode': 'cash', 'pay-paid_on': '2026-07-01'}).status_code, 403)

    def test_a_student_sees_only_their_own_fees_and_receipts(self):
        mine = self.as_user(self.stud1)
        response = mine.get('/fees/me/')
        self.assertContains(response, self.receipt.display_number)
        self.assertEqual(mine.get('/fees/receipts/%d/' % self.receipt.pk).status_code, 200)
        other = self.as_user(self.stud2)
        self.assertNotContains(other.get('/fees/me/'), self.receipt.display_number)
        self.assertEqual(other.get('/fees/receipts/%d/' % self.receipt.pk).status_code, 404)
        self.assertEqual(self.as_user(self.staff1).get('/fees/me/').status_code, 403)

    def test_management_reads_reports_and_receipts_only(self):
        client = self.as_user(self.principal)
        for path in ('/fees/reports/dues/', '/fees/reports/day/', '/fees/receipts/%d/' % self.receipt.pk):
            self.assertEqual(client.get(path).status_code, 200, path)
        self.assertNotContains(client.get('/fees/reports/dues/'), '/fees/students/')
        self.assertNotContains(client.get('/fees/receipts/%d/' % self.receipt.pk), 'Cancel receipt')

    def test_accounts_is_refused_every_page_outside_fees_and_changes_nothing(self):
        client = self.as_user(self.accounts)
        before = self.snapshot()
        wrong = []
        allowed_names = {'user_logout', 'profile_photo'}
        for path, view, name in all_routes():
            if getattr(view, 'is_public', False) or path.startswith('/fees/') or name in allowed_names:
                continue
            for method in ('get', 'post'):
                response = getattr(client, method)(path)
                ok = response.status_code in (403, 405) or (response.status_code == 302 and response['Location'] == '/fees/')
                if not ok:
                    wrong.append((method, path, response.status_code))
        self.assertEqual(wrong, [])
        self.assertEqual(self.snapshot(), before)

    def test_accounts_lands_on_the_fees_desk_after_signing_in(self):
        from colleges.tests.base import HOST_A, PASSWORD
        response = Client(HTTP_HOST=HOST_A).post('/doLogin/', {'email': 'accounts@a.in', 'password': PASSWORD})
        self.assertEqual((response.status_code, response['Location']), (302, '/fees/'))


class IsolationTests(FeesWorld):
    def test_college_b_cannot_see_college_a_fees(self):
        self.charge()
        receipt = self.pay(self.s1, 1000)
        other = self.make_user(self.college_b, 'accounts@b.in', '6', 'Bee', 'Accounts')
        client = Client(HTTP_HOST=HOST_B)
        with tenant_context(self.college_b):
            client.force_login(other, backend=EMAIL_BACKEND)
        self.assertEqual(client.get('/fees/receipts/%d/' % receipt.pk).status_code, 404)
        self.assertEqual(client.get('/fees/students/%d/' % self.s1.pk).status_code, 404)
        self.assertNotContains(client.get('/fees/reports/dues/'), str(self.stud1.last_name) + '</a>')
        self.assertNotContains(client.get('/fees/reports/day/?date=2026-07-01'), receipt.display_number)
        # a College A session is useless on College B's host
        self.assertEqual(self.as_user(self.accounts).get('/fees/', HTTP_HOST=HOST_B).status_code, 302)


class CounterTests(FeesWorld):
    def test_taking_a_payment_at_the_counter_prints_a_receipt(self):
        self.charge()
        client = self.as_user(self.accounts)
        response = client.post('/fees/students/%d/pay/' % self.s1.pk, {'pay-amount': '1000', 'pay-mode': 'cash', 'pay-paid_on': '2026-07-01'})
        self.assertEqual(response.status_code, 302)
        page = client.get(response['Location'])
        self.assertContains(page, 'RCPT/2026-27/000001')
        self.assertContains(page, '<th class="text-right" id="receipt-total">1,000</th>', html=True)
        self.assertContains(page, 'computer-generated receipt')

    def test_a_refused_payment_says_why_and_writes_nothing(self):
        from fees.models import Receipt
        self.charge()
        client = self.as_user(self.accounts)
        response = client.post('/fees/students/%d/pay/' % self.s1.pk, {'pay-amount': '999999', 'pay-mode': 'cash', 'pay-paid_on': '2026-07-01'}, follow=True)
        self.assertContains(response, 'more than everything this student owes')
        response = client.post('/fees/students/%d/pay/' % self.s1.pk, {'pay-amount': '10', 'pay-mode': 'cheque', 'pay-paid_on': '2026-07-01'}, follow=True)
        self.assertContains(response, 'reference number')
        with self.tenant():
            self.assertFalse(Receipt.objects.exists())

    def test_concessions_and_waivers_through_the_counter_page(self):
        self.charge()
        accounts, admin = self.as_user(self.accounts), self.as_user(self.admin)
        page = accounts.get('/fees/students/%d/' % self.s1.pk).content.decode()
        ids = __import__('re').findall(r' id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)), 'every field id on the counter page is unique')
        accounts.post('/fees/students/%d/concessions/add/' % self.s1.pk, {'con-kind': 'amount', 'con-amount': '1000',
                                                                          'con-head': self.exam.pk, 'con-reason': 'sibling'})
        admin.post('/fees/students/%d/concessions/add/' % self.s2.pk, {'con-kind': 'percent', 'con-percent': '10', 'con-reason': 'merit'})
        with self.tenant():
            self.assertEqual(sorted(c.status for c in __import__('fees.models', fromlist=['Concession']).Concession.objects.all()),
                             ['approved', 'requested'])
        self.assertEqual(self.dues(self.s2, D(2026, 7, 1))[1].concession, 4200 * RS)
        today_fine = self.dues(self.s1, timezone.localdate())[1].fine_due
        if today_fine:  # instalment 1 is past due today
            response = admin.post('/fees/students/%d/waive/' % self.s1.pk, {'waive-instalment': self.inst1.pk, 'waive-amount': '10',
                                                                            'waive-note': 'hardship'}, follow=True)
            self.assertContains(response, 'Fine waived')
            self.assertEqual(self.dues(self.s1, timezone.localdate())[1].fine_due, today_fine - 10 * RS)

    def test_the_counter_page_shows_what_is_due(self):
        self.charge()
        page = self.as_user(self.accounts).get('/fees/students/%d/' % self.s1.pk)
        due_today = self.total_due(self.s1, timezone.localdate())  # includes today's late fine, if instalment 1 is past due
        self.assertGreaterEqual(due_today, 84000 * RS)
        self.assertContains(page, 'Due: Rs %s' % rupees(due_today))
        self.assertContains(page, 'Take payment and print receipt')

    def test_a_cheque_bounces_from_the_receipt_page(self):
        self.charge()
        receipt = self.pay(self.s1, 500, 'cheque', reference='CHQ 1')
        client = self.as_user(self.accounts)
        self.assertEqual(client.post('/fees/receipts/%d/bounce/' % receipt.pk, {'note': 'signature mismatch'}).status_code, 302)
        self.assertContains(client.get('/fees/receipts/%d/' % receipt.pk), 'BOUNCED')
        self.assertEqual(self.total_due(self.s1, D(2026, 7, 1)), 84000 * RS)

    def test_the_admin_cancels_a_receipt_with_a_reason(self):
        self.charge()
        receipt = self.pay(self.s1, 500)
        client = self.as_user(self.admin)
        response = client.post('/fees/receipts/%d/cancel/' % receipt.pk, {'note': ''}, follow=True)
        self.assertContains(response, 'reason is required')
        client.post('/fees/receipts/%d/cancel/' % receipt.pk, {'note': 'typed the wrong amount'})
        self.assertContains(client.get('/fees/receipts/%d/' % receipt.pk), 'CANCELLED')

    def test_deleting_a_student_with_fee_records_is_refused_cleanly(self):
        self.charge()
        response = self.as_user(self.admin).post('/student/delete/%d' % self.s1.pk, follow=True)
        self.assertContains(response, 'fee records')
        with self.tenant():
            self.s1.refresh_from_db()


class ReportTests(FeesWorld):
    def test_dues_report_and_its_excel_export_are_right_and_audited(self):
        from fees import services
        self.charge()
        self.give_concession(self.s1, kind='percent', percent=25, head=self.tuition)
        self.pay(self.s1, 20000, day=D(2026, 7, 10))
        with self.tenant():
            rows, totals = services.dues_report(day=D(2026, 7, 10))
        self.assertEqual([(r['student'].pk, r['due'] / RS) for r in rows], [(self.s1.pk, 44000), (self.s2.pk, 84000)])
        self.assertEqual(totals['paid'], 20000 * RS)
        with self.tenant():
            rows, _ = services.dues_report(day=D(2026, 7, 10), head=self.exam.pk)
            self.assertEqual([r['due'] / RS for r in rows], [4000, 4000])
            rows, _ = services.dues_report(day=D(2026, 7, 1), overdue_only=True)
            self.assertEqual(rows, [])
        client = self.as_user(self.principal)
        response = client.get('/fees/reports/dues/?format=xlsx&programme=%d' % self.prog1)
        self.assertEqual(response['Content-Type'].split(';')[0], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        with self.tenant():
            self.assertTrue(AuditLog.objects.filter(action='export', model_label='fees.DuesReport').exists())
        self.assertEqual(client.get('/fees/reports/dues/?programme=abc').status_code, 404)

    def test_day_end_totals_by_mode_and_person_leave_out_bounced_and_cancelled(self):
        from fees import services
        self.charge()
        day = D(2026, 7, 1)
        self.pay(self.s1, 1000, day=day)
        self.pay(self.s2, 500, day=day, by=self.admin)
        self.pay(self.s2, 300, 'cheque', day=day, reference='C1')
        bounced = self.pay(self.s1, 200, 'cheque', day=day, reference='C2')
        cancelled = self.pay(self.s1, 100, day=day)
        with self.tenant():
            services.mark_bounced(bounced, self.accounts, 'no funds')
            services.cancel_receipt(cancelled, self.admin, 'duplicate')
            data = services.day_collection(day)
        self.assertEqual((data['total'], data['cash'], data['pending']), (1800 * RS, 1500 * RS, 300 * RS))
        self.assertEqual(data['by_mode'], {'Cash': 1500 * RS, 'Cheque': 300 * RS})
        self.assertEqual(data['by_user'], {'Anu Accounts': 1300 * RS, 'Ada Admin': 500 * RS})
        page = self.as_user(self.accounts).get('/fees/reports/day/?date=2026-07-01')
        self.assertContains(page, '<span id="day-total">1,800</span>', html=True)
        self.assertEqual(self.as_user(self.accounts).get('/fees/reports/day/?date=nope').status_code, 404)

    def test_the_dues_report_uses_the_same_number_of_queries_for_any_number_of_students(self):
        from main_app.models import CustomUser, Student
        self.charge()
        client = self.as_user(self.accounts)

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(client.get('/fees/reports/dues/').status_code, 200)
            return len(ctx)
        few = count()
        with self.tenant():
            for i in range(25):
                user = CustomUser.objects.create_user('many%d@a.in' % i, 'x', user_type='3', first_name='M', last_name=str(i))
                Student.objects.filter(admin=user).update(section_id=self.sec1)
        self.charge()
        self.assertEqual(count(), few)

    def test_the_counter_page_uses_a_fixed_number_of_queries(self):
        self.charge()
        client = self.as_user(self.accounts)
        path = '/fees/students/%d/' % self.s1.pk
        with CaptureQueriesContext(connection) as before:
            client.get(path)
        for _ in range(5):
            self.pay(self.s1, 10)
        with CaptureQueriesContext(connection) as after:
            client.get(path)
        self.assertEqual(len(after), len(before))
