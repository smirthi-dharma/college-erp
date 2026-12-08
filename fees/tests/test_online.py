"""Part 2 checks 1, 2, 4, 5, 11-15, 18, 22, 23: Razorpay keys, online payment, webhook, parent links, refunds, reconciliation.

Razorpay itself is replaced by `FakeRazorpay` (fees.razorpay._http); signatures are made here with hashlib, the way
Razorpay makes them.
"""
import datetime
import hashlib
import hmac
import json
from unittest import mock

from cryptography.fernet import Fernet
from django.test import Client, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from colleges.tests.base import EMAIL_BACKEND, HOST_A, HOST_B

from .base import RS, FeesWorld

KEY_A, SECRET_A, HOOK_A = 'rzp_test_AAAA1111', 'secret-a-0001', 'hook-a-0001'  # pragma: allowlist secret
KEY_B, SECRET_B, HOOK_B = 'rzp_test_BBBB2222', 'secret-b-0002', 'hook-b-0002'  # pragma: allowlist secret


class FakeRazorpay:
    def __init__(self):
        self.calls, self.payments, self.listed, self.orders = [], {}, [], 0

    def __call__(self, method, path, creds, json=None, params=None):
        self.calls.append((method, path, creds.key_id))
        if creds.key_secret == 'wrong':  # pragma: allowlist secret
            return 401, {'error': {'description': 'Authentication failed'}}
        if method == 'POST' and path == '/orders':
            self.orders += 1
            return 200, {'id': 'order_%s_%d' % (creds.key_id[-4:], self.orders), 'amount': json['amount'], 'status': 'created'}
        if method == 'GET' and path == '/orders':
            return 200, {'items': []}
        if method == 'GET' and path.startswith('/payments/'):
            return (200, self.payments[path.split('/')[-1]]) if path.split('/')[-1] in self.payments else (404, {})
        if method == 'GET' and path == '/payments':
            return 200, {'items': self.listed}
        return 400, {'error': {'description': 'unexpected call'}}


def checkout_sig(order_id, payment_id, secret=SECRET_A):
    return hmac.new(secret.encode(), ('%s|%s' % (order_id, payment_id)).encode(), hashlib.sha256).hexdigest()


TEST_KEY = Fernet.generate_key().decode()


@override_settings(FIELD_ENCRYPTION_KEYS=[TEST_KEY], FIELD_ENCRYPTION_KEY='', RAZORPAY_MODE='test')
class OnlineWorld(FeesWorld):
    def setUp(self):
        super().setUp()
        self.fake = FakeRazorpay()
        patcher = mock.patch('fees.razorpay._http', self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        from fees import razorpay
        with tenant_context(self.college_a):
            razorpay.save_keys(KEY_A, SECRET_A, HOOK_A)
        with tenant_context(self.college_b):
            razorpay.save_keys(KEY_B, SECRET_B, HOOK_B)
        self.charge()

    def start(self, rupees=1000, student=None):
        from fees import services
        with self.tenant():
            order, _ = services.start_order(student or self.s1, rupees * RS)
        return order

    def captured(self, order, payment_id='pay_1', amount=None, status='captured'):
        self.fake.payments[payment_id] = {'id': payment_id, 'order_id': order.order_id, 'amount': order.amount if amount is None else amount,
                                          'status': status}
        return self.fake.payments[payment_id]

    def hook(self, event, payload, secret=HOOK_A, host=HOST_A):
        body = json.dumps({'event': event, 'payload': payload}).encode()
        sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return Client(HTTP_HOST=host, enforce_csrf_checks=True).post('/fees/razorpay/webhook/', body, content_type='application/json',
                                                                    HTTP_X_RAZORPAY_SIGNATURE=sig)

    def callback(self, order, payment_id='pay_1', signature=None, client=None):
        client = client or Client(HTTP_HOST=HOST_A, enforce_csrf_checks=True)
        return client.post('/fees/online/callback/', {'razorpay_order_id': order.order_id, 'razorpay_payment_id': payment_id,
                                                      'razorpay_signature': signature or checkout_sig(order.order_id, payment_id)})

    def receipts(self):
        from fees.models import Receipt
        with self.tenant():
            return list(Receipt.objects.order_by('pk'))


class KeysTests(OnlineWorld):
    def test_orders_use_only_the_current_colleges_own_keys(self):
        self.start()
        with tenant_context(self.college_b):
            from fees import razorpay
            razorpay.create_order(100, 'x', {})
        self.assertEqual([c[2] for c in self.fake.calls if c[1] == '/orders'], [KEY_A, KEY_B])

    def test_without_keys_nothing_can_be_charged(self):
        from fees import razorpay, services
        from messaging.models import CollegeSecret
        with self.tenant():
            CollegeSecret.objects.filter(name__startswith='razorpay').delete()
            with self.assertRaises(razorpay.NotConfigured):
                services.start_order(self.s1, 100 * RS)
        self.assertEqual(self.fake.calls, [])

    def test_the_admin_saves_keys_only_after_razorpay_accepts_them_and_never_sees_the_secret_again(self):
        client = self.as_user(self.admin)
        response = client.post('/fees/razorpay/', {'key_id': 'rzp_test_NEWK9999', 'key_secret': 'wrong', 'webhook_secret': 'h'})
        self.assertContains(response, 'did not accept these keys')
        response = client.post('/fees/razorpay/', {'key_id': 'rzp_test_NEWK9999', 'key_secret': 'brand-new-secret-77', 'webhook_secret': 'hook-new-88'},
                               follow=True)
        self.assertContains(response, 'ending 9999')
        page = response.content.decode()
        for secret in ('brand-new-secret-77', 'hook-new-88', 'rzp_test_NEWK9999'):
            self.assertNotIn(secret, page)
        from audit_trail.models import AuditLog
        with self.tenant():
            logged = json.dumps([a.changes for a in AuditLog.objects.filter(model_label='messaging.CollegeSecret')])
        self.assertNotIn('brand-new-secret-77', logged)

    def test_a_live_key_is_refused_here_and_a_test_key_on_a_live_server(self):
        client = self.as_user(self.admin)
        self.assertContains(client.post('/fees/razorpay/', {'key_id': 'rzp_live_XXXX0000', 'key_secret': 's'}), 'only accepts test keys')
        with override_settings(RAZORPAY_MODE='live'):
            self.assertContains(client.post('/fees/razorpay/', {'key_id': 'rzp_test_XXXX0000', 'key_secret': 's'}), 'only accepts live keys')
            from fees import razorpay
            with self.tenant():
                self.assertFalse(razorpay.configured())  # the saved test keys stop working on a live server

    def test_only_the_college_admin_manages_keys_and_reconciles(self):
        for user in (self.accounts, self.principal, self.stud1):
            client = self.as_user(user)
            self.assertEqual(client.get('/fees/razorpay/').status_code, 403)
            self.assertEqual(client.get('/fees/reconcile/').status_code, 403)


class PayingTests(OnlineWorld):
    def test_a_student_pays_online_and_gets_one_receipt_however_often_razorpay_reports_it(self):
        self.due_before = self.total_due(self.s1, timezone.localdate())
        client = self.as_user(self.stud1)
        self.assertContains(client.get('/fees/me/'), 'Pay online')
        response = client.post('/fees/me/pay/', {'amount': '1000'})
        self.assertContains(response, 'checkout.razorpay.com/v1/checkout.js')
        self.assertIn('checkout.razorpay.com', response['Content-Security-Policy'])
        from fees.models import OnlineOrder
        with self.tenant():
            order = OnlineOrder.objects.get()
        self.assertContains(response, 'data-order="%s"' % order.order_id)
        self.captured(order)
        back = self.callback(order, client=client)
        receipt = self.receipts()[0]
        self.assertEqual((back.status_code, back['Location']), (302, '/fees/receipts/%d/' % receipt.pk))
        self.assertEqual((receipt.mode, receipt.reference, receipt.amount), ('online', 'pay_1', 1000 * RS))
        for _ in range(2):
            self.assertEqual(self.hook('payment.captured', {'payment': {'entity': self.fake.payments['pay_1']}}).status_code, 200)
            self.callback(order)
        self.assertEqual(len(self.receipts()), 1)
        today = timezone.localdate()
        self.assertEqual(self.total_due(self.s1, today), self.due_before - 1000 * RS)  # (today the late fine is paid first)

    def test_the_webhook_alone_credits_a_payment_whose_browser_was_closed(self):
        order = self.start()
        payment = self.captured(order, 'pay_9')
        self.assertEqual(self.hook('order.paid', {'payment': {'entity': payment}, 'order': {'entity': {'id': order.order_id}}}).status_code, 200)
        self.assertEqual([r.reference for r in self.receipts()], ['pay_9'])
        self.callback(order, 'pay_9')  # the browser comes back late
        self.assertEqual(len(self.receipts()), 1)

    def test_failed_or_abandoned_payments_leave_no_receipt(self):
        from fees.models import OnlineOrder
        order = self.start()
        client = Client(HTTP_HOST=HOST_A, enforce_csrf_checks=True)
        response = client.post('/fees/online/callback/', {'error[code]': 'BAD_REQUEST_ERROR', 'error[description]': 'Payment declined',
                                                          'error[metadata]': json.dumps({'order_id': order.order_id, 'payment_id': 'pay_x'})})
        self.assertContains(response, 'did not go through')
        with self.tenant():
            self.assertEqual(OnlineOrder.objects.get().status, 'created')  # an unsigned failure report changes nothing
        self.hook('payment.failed', {'payment': {'entity': {'id': 'pay_x', 'order_id': order.order_id, 'amount': order.amount,
                                                            'status': 'failed', 'error_description': 'Payment declined'}}})
        other = self.start(500)
        self.hook('payment.failed', {'payment': {'entity': {'id': 'pay_y', 'order_id': other.order_id, 'amount': other.amount,
                                                            'status': 'failed', 'error_description': 'Bank declined'}}})
        with self.tenant():
            self.assertEqual(sorted(OnlineOrder.objects.values_list('status', flat=True)), ['failed', 'failed'])
        self.assertEqual(self.receipts(), [])
        self.assertEqual(self.total_due(self.s1, datetime.date(2026, 7, 1)), 84000 * RS)

    def test_a_forged_return_or_a_payment_that_is_not_captured_is_not_credited(self):
        order = self.start()
        self.captured(order)
        self.assertEqual(self.callback(order, signature='0' * 64).status_code, 400)
        self.assertEqual(self.callback(order, signature=checkout_sig(order.order_id, 'pay_1', SECRET_B)).status_code, 400)
        self.captured(order, 'pay_2', status='authorized')
        self.assertContains(self.callback(order, 'pay_2'), 'being confirmed')
        self.assertEqual(self.receipts(), [])

    def test_an_amount_mismatch_is_not_credited_and_is_flagged(self):
        from fees.models import OnlineOrder
        order = self.start()
        payment = self.captured(order, amount=order.amount - 100)
        self.hook('payment.captured', {'payment': {'entity': payment}})
        with self.tenant():
            self.assertEqual(OnlineOrder.objects.get().status, 'mismatch')
        self.assertEqual(self.receipts(), [])
        self.assertContains(self.as_user(self.admin).get('/fees/reconcile/'), 'Not credited')

    def test_amounts_are_limited_to_what_is_due(self):
        client = self.as_user(self.stud1)
        self.assertContains(client.post('/fees/me/pay/', {'amount': '90000'}, follow=True), 'more than what is due')
        self.assertContains(client.post('/fees/me/pay/', {'amount': '0.50'}, follow=True), 'at least Rs 1')
        self.assertEqual([c for c in self.fake.calls if c[1] == '/orders'], [])

    def test_money_paid_beyond_what_is_due_is_kept_on_the_receipt_as_excess(self):
        order = self.start(1000)
        self.pay(self.s1, 84000)  # everything paid at the counter meanwhile
        self.hook('payment.captured', {'payment': {'entity': self.captured(order)}})
        online = self.receipts()[-1]
        self.assertEqual((online.amount, online.excess), (1000 * RS, 1000 * RS))
        self.assertContains(self.as_user(self.admin).get('/fees/reconcile/'), online.display_number)


class WebhookSafetyTests(OnlineWorld):
    def test_a_webhook_signed_with_another_colleges_secret_changes_nothing(self):
        order = self.start()
        payment = self.captured(order)
        self.assertEqual(self.hook('payment.captured', {'payment': {'entity': payment}}, secret=HOOK_B).status_code, 400)
        self.assertEqual(self.receipts(), [])

    def test_college_b_cannot_credit_college_a_orders(self):
        order = self.start()
        payment = self.captured(order)
        self.assertEqual(self.hook('payment.captured', {'payment': {'entity': payment}}, secret=HOOK_B, host=HOST_B).status_code, 200)
        self.assertEqual(self.receipts(), [])
        from fees.models import Receipt
        with tenant_context(self.college_b):
            self.assertFalse(Receipt.objects.exists())

    def test_bad_bodies_are_refused(self):
        client = Client(HTTP_HOST=HOST_A)
        self.assertEqual(client.post('/fees/razorpay/webhook/', b'{}', content_type='application/json').status_code, 400)
        self.assertEqual(client.get('/fees/razorpay/webhook/').status_code, 405)


class ParentLinkTests(OnlineWorld):
    def make_link(self):
        from fees import services
        with self.tenant():
            return services.make_link(self.s1, self.accounts)

    def test_the_link_shows_only_name_roll_number_and_amount_and_pays(self):
        with self.tenant():
            self.s1.roll_number = 'R-77'
            self.s1.save()
        link = self.make_link()
        self.assertGreaterEqual(len(link.token), 43)  # 32 random bytes
        page = Client(HTTP_HOST=HOST_A).get('/pay/%s/' % link.token)
        self.assertContains(page, 'R-77')
        self.assertContains(page, self.stud1.first_name)
        for private in (self.stud1.email, 'Instalment', 'Tuition', 'Logout', 'sidebar'):
            self.assertNotContains(page, private)
        response = Client(HTTP_HOST=HOST_A).post('/pay/%s/' % link.token)
        self.assertContains(response, 'data-order=')
        from fees.models import OnlineOrder
        with self.tenant():
            order = OnlineOrder.objects.get()
        self.assertEqual(order.link_id, link.pk)
        self.hook('payment.captured', {'payment': {'entity': self.captured(order)}})
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(Client(HTTP_HOST=HOST_A).get('/pay/%s/' % link.token).status_code, 404)  # used

    def test_expired_tampered_or_switched_off_links_are_404(self):
        from fees.models import FeeSettings, PayLink
        link = self.make_link()
        client = Client(HTTP_HOST=HOST_A)
        self.assertEqual(client.get('/pay/%sx/' % link.token).status_code, 404)
        self.assertEqual(client.get('/pay/%s/' % link.token, HTTP_HOST=HOST_B).status_code, 404)
        with self.tenant():
            settings = FeeSettings.current()
            settings.parent_links = False
            settings.save()
        self.assertEqual(client.get('/pay/%s/' % link.token).status_code, 404)
        with self.tenant():
            settings.parent_links = True
            settings.save()
            PayLink.objects.filter(pk=link.pk).update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
        self.assertEqual(client.get('/pay/%s/' % link.token).status_code, 404)

    def test_accounts_makes_links_from_the_counter_page(self):
        response = self.as_user(self.accounts).post('/fees/students/%d/link/' % self.s1.pk, follow=True)
        self.assertContains(response, '/pay/')
        self.assertEqual(self.as_user(self.stud1).post('/fees/students/%d/link/' % self.s1.pk).status_code, 403)


class RefundTests(OnlineWorld):
    def paid_online(self, rupees=1000):
        order = self.start(rupees)
        self.hook('payment.captured', {'payment': {'entity': self.captured(order)}})
        return self.receipts()[-1]

    def test_a_razorpay_refund_is_recorded_once_and_puts_the_amount_back_as_due(self):
        today = timezone.localdate()
        before = self.total_due(self.s1, today)
        receipt = self.paid_online()
        refund = {'refund': {'entity': {'id': 'rfnd_1', 'payment_id': 'pay_1', 'amount': 400 * RS, 'status': 'processed'}}}
        for _ in range(2):
            self.hook('refund.processed', refund)
        with self.tenant():
            self.assertEqual(list(receipt.refunds.values_list('amount', flat=True)), [400 * RS])
        self.assertEqual(self.total_due(self.s1, today), before - 600 * RS)
        self.assertContains(self.as_user(self.admin).get('/fees/receipts/%d/' % receipt.pk), 'rfnd_1')

    def test_an_online_receipt_cannot_be_cancelled_and_manual_refunds_need_a_reference(self):
        from fees import services
        today = timezone.localdate()
        before = self.total_due(self.s1, today)
        receipt = self.paid_online()
        with self.tenant():
            with self.assertRaises(services.FeeError):
                services.cancel_receipt(receipt, self.admin, 'no')
            with self.assertRaises(services.FeeError):
                services.record_refund(receipt, 100 * RS, self.admin)
            with self.assertRaises(services.FeeError):
                services.record_refund(receipt, 2000 * RS, self.admin, reference='UTR1')
        cash = self.pay(self.s1, 500)
        response = self.as_user(self.admin).post('/fees/receipts/%d/refund/' % cash.pk,
                                                 {'refund-amount': '200', 'refund-reference': 'CHQ 9', 'refund-reason': 'left college'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.total_due(self.s1, today), before - (1000 + 500 - 200) * RS)
        self.assertEqual(self.as_user(self.accounts).post('/fees/receipts/%d/refund/' % cash.pk,
                                                          {'refund-amount': '1', 'refund-reference': 'x'}).status_code, 403)

    def test_two_refunds_give_back_different_parts(self):
        from fees import services
        receipt = self.pay(self.s1, 1000, day=datetime.date(2026, 7, 20))  # fine 250, tuition 750
        with self.tenant():
            services.record_refund(receipt, 500 * RS, self.admin, reference='R1')
            services.record_refund(receipt, 500 * RS, self.admin, reference='R2')
            with self.assertRaises(services.FeeError):
                services.record_refund(receipt, 1 * RS, self.admin, reference='R3')
        due = self.dues(self.s1, datetime.date(2026, 7, 20))[1]
        self.assertEqual((due.heads[self.tuition]['paid'], due.fine_paid), (0, 0))


class ReconcileAndTileTests(OnlineWorld):
    def test_reconciliation_lists_payments_missing_on_either_side(self):
        order = self.start()
        payment = self.captured(order)
        self.hook('payment.captured', {'payment': {'entity': payment}})
        self.fake.listed = [payment, {'id': 'pay_stray', 'order_id': 'order_zz', 'amount': 777 * RS, 'status': 'captured'}]
        page = self.as_user(self.admin).get('/fees/reconcile/')
        self.assertContains(page, '1 payment match')
        self.assertContains(page, 'pay_stray')

    def test_the_dashboard_tile_matches_the_dues_report(self):
        from academics.models import AcademicTerm
        from dashboard import services as dashboard
        from fees import services
        self.pay(self.s1, 1000, day=timezone.localdate())
        with self.tenant():
            term = AcademicTerm.objects.get(pk=self.term)
            tile = dashboard.tiles(term)['fees']
            rows, totals = services.dues_report()
        self.assertEqual((tile['due'], tile['overdue'], tile['students'], tile['collected']), (totals['due'], totals['overdue'], 2, 1000 * RS))
        page = self.as_user(self.principal).get('/dashboard/')
        self.assertContains(page, 'Rs 1,000</div>', html=False)
        self.assertNotContains(page, 'No fees charged yet')


class NoLoginNeededTests(OnlineWorld):
    def test_razorpay_pages_are_the_only_new_public_pages(self):
        from main_app.tests.test_access_control import EXPECTED_PUBLIC_VIEWS, all_routes
        public = {name or path.lstrip('/') for path, view, name in all_routes() if getattr(view, 'is_public', False)}
        self.assertEqual(public - EXPECTED_PUBLIC_VIEWS, set())
        self.assertTrue({'fees_razorpay_webhook', 'fees_online_callback', 'fees_parent_pay'} <= EXPECTED_PUBLIC_VIEWS)

    def test_a_logged_in_student_is_not_needed_for_the_return_page(self):
        client = Client(HTTP_HOST=HOST_A)
        with tenant_context(self.college_a):
            client.force_login(self.stud2, backend=EMAIL_BACKEND)
        order = self.start()
        self.captured(order)
        response = self.callback(order, client=client)  # someone else's browser: shows the receipt number only
        self.assertContains(response, self.receipts()[0].display_number)
