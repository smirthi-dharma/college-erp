"""Online payment pages: Razorpay keys, the student's and the parent's payment, Razorpay's return and webhook, refunds,
reconciliation (docs/FEES_ACCEPTANCE.md, part 2).

Money is credited only after Razorpay confirms it: the browser return is checked with the Checkout signature and then the
payment is fetched from Razorpay; the webhook is checked with the college's webhook secret. Either one credits the order,
once (`services.credit_order`).
"""
import datetime
import json
import logging

from django import forms
from django.contrib import messages
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from main_app.access import ACCOUNTS, COLLEGE_ADMIN, STUDENT, public_view, role_required
from main_app.models import Student

from . import razorpay, services
from .forms import RupeeField, StyledForm
from .models import FeeSettings, OnlineOrder, PayLink, Receipt, rupees
from .services import FeeError

logger = logging.getLogger(__name__)
desk = role_required(COLLEGE_ADMIN, ACCOUNTS, strict=True)
admin_only = role_required(COLLEGE_ADMIN, strict=True)
student_only = role_required(STUDENT, strict=True)


class KeysForm(StyledForm):
    key_id = forms.CharField(max_length=60, label='Key id (rzp_test_... or rzp_live_...)')
    key_secret = forms.CharField(max_length=100, widget=forms.PasswordInput, label='Key secret')
    webhook_secret = forms.CharField(max_length=100, widget=forms.PasswordInput, required=False,
                                     label='Webhook secret (leave empty to keep the saved one)')

    def clean_key_id(self):
        key_id = self.cleaned_data['key_id'].strip()
        mode = razorpay.mode_of(key_id)
        if not mode:
            raise forms.ValidationError('A Razorpay key id starts with rzp_test_ or rzp_live_.')
        if mode != razorpay.allowed_mode():
            raise forms.ValidationError('This server only accepts %s keys; that is a %s key.' % (razorpay.allowed_mode(), mode))
        return key_id


class AmountForm(StyledForm):
    amount = RupeeField(label='Amount to pay (Rs)')


class RefundForm(StyledForm):
    amount = RupeeField(label='Amount refunded (Rs)')
    reference = forms.CharField(max_length=100, label='Reference (cheque number, UTR or Razorpay refund id)')
    reason = forms.CharField(max_length=300, required=False)


# --- keys (college admin) ---------------------------------------------------------------------------------------------

@admin_only
def keys(request):
    form = KeysForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        problem = razorpay.check_keys(data['key_id'], data['key_secret'])
        if problem:
            form.add_error(None, 'Razorpay did not accept these keys, so they were not saved. %s' % problem)
        else:
            razorpay.save_keys(data['key_id'], data['key_secret'], data['webhook_secret'])
            messages.success(request, 'Keys checked with Razorpay and saved.')
            return redirect('fees_keys')
    webhook_url = request.build_absolute_uri(reverse('fees_razorpay_webhook'))
    return render(request, 'fees/keys.html', {'form': form, 'saved': razorpay.shown(), 'allowed': razorpay.allowed_mode(),
                                              'webhook_url': webhook_url, 'page_title': 'Online payments (Razorpay)'})


# --- paying ------------------------------------------------------------------------------------------------------------

def _checkout(request, order, creds, student, back):
    return render(request, 'fees/checkout.html', {
        'order': order, 'key_id': creds.key_id, 'student': student, 'mode': creds.mode, 'back': back,
        'callback': request.build_absolute_uri(reverse('fees_online_callback')), 'page_title': 'Pay online'})


@student_only
@require_POST
def student_pay_online(request):
    student = get_object_or_404(Student, admin=request.user)
    form = AmountForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter an amount.')
        return redirect('fees_mine')
    try:
        order, creds = services.start_order(student, form.cleaned_data['amount'], user=request.user)
    except (FeeError, razorpay.RazorpayError) as error:
        messages.error(request, str(error))
        return redirect('fees_mine')
    return _checkout(request, order, creds, student, reverse('fees_mine'))


def _usable_link(token):
    link = PayLink.objects.select_related('student__admin').filter(token=token).first()
    if link is None or not link.usable or not FeeSettings.current().parent_links:
        raise Http404('This payment link is not valid. Ask the college office for a new one.')
    return link


@public_view  # a parent without a login: the unguessable token is the key, and the page shows only name, roll no., amount
def parent_pay(request, token):
    link = _usable_link(token)
    due_now = min(link.amount, services.total_due(link.student))
    if request.method == 'POST':
        if due_now <= 0:
            raise Http404('Nothing is due.')
        try:
            order, creds = services.start_order(link.student, due_now, link=link)
        except (FeeError, razorpay.RazorpayError) as error:
            return render(request, 'fees/parent_pay.html', {'link': link, 'due_now': due_now, 'error': str(error)}, status=400)
        return _checkout(request, order, creds, link.student, reverse('fees_parent_pay', args=[token]))
    return render(request, 'fees/parent_pay.html', {'link': link, 'due_now': due_now, 'configured': razorpay.configured()})


@desk
@require_POST
def make_link(request, pk):
    student = get_object_or_404(Student, pk=pk)
    if not FeeSettings.current().parent_links:
        messages.error(request, 'Parent payment links are turned off for this college.')
        return redirect('fees_student', pk)
    try:
        link = services.make_link(student, request.user)
    except FeeError as error:
        messages.error(request, str(error))
        return redirect('fees_student', pk)
    url = request.build_absolute_uri(reverse('fees_parent_pay', args=[link.token]))
    messages.success(request, 'Payment link for Rs %s, valid 7 days, one payment: %s' % (rupees(link.amount), url))
    return redirect('fees_student', pk)


# --- Razorpay's return and webhook ---------------------------------------------------------------------------------------

@csrf_exempt  # Razorpay posts the browser back here after Checkout; the payment signature protects it, not a CSRF token
@public_view
@require_POST
def callback(request):
    order_id = request.POST.get('razorpay_order_id', '')
    payment_id = request.POST.get('razorpay_payment_id', '')
    signature = request.POST.get('razorpay_signature', '')
    if not order_id:  # a failed or cancelled payment: Razorpay sends error[...] fields. They are not signed, so they change
        # nothing; the signed payment.failed webhook marks the order failed.
        return render(request, 'fees/paid.html', {'ok': False, 'message': 'The payment did not go through. No money was taken; you can try again.'})
    order = OnlineOrder.objects.filter(order_id=order_id).first()
    try:
        creds = razorpay.credentials()
    except razorpay.NotConfigured:
        creds = None
    if order is None or creds is None or not razorpay.checkout_signature_ok(order_id, payment_id, signature, creds):
        return render(request, 'fees/paid.html', {'ok': False, 'message': 'This payment could not be confirmed.'}, status=400)
    try:
        payment = razorpay.fetch_payment(payment_id)
    except razorpay.RazorpayError:
        payment = {}
    receipt = None
    if payment.get('order_id') == order_id:
        receipt = services.credit_order(order_id, payment_id, payment.get('amount', 0), payment.get('status', ''), 'browser return')
    if receipt is None:
        order.refresh_from_db()
        if order.status == OnlineOrder.MISMATCH:
            return render(request, 'fees/paid.html', {'ok': False, 'message': 'The amount did not match. The college office will check it.'})
        return render(request, 'fees/paid.html', {'ok': True, 'pending': True,
                                                  'message': 'Payment received by Razorpay and being confirmed. The receipt appears in a few minutes.'})
    if request.user.is_authenticated and receipt.student.admin_id == request.user.pk:
        return redirect('fees_receipt', receipt.pk)  # the student who paid: straight to the full receipt
    return render(request, 'fees/paid.html', {'ok': True, 'receipt': receipt})


@csrf_exempt  # called by Razorpay's servers: protected by the college's webhook secret
@public_view
@require_POST
def webhook(request):
    try:
        creds = razorpay.credentials(require_webhook=True)
    except razorpay.NotConfigured:
        return HttpResponseBadRequest('Not configured.')
    if not razorpay.webhook_signature_ok(request.body, request.headers.get('X-Razorpay-Signature', ''), creds):
        return HttpResponseBadRequest('Bad signature.')
    try:
        event = json.loads(request.body)
    except ValueError:
        return HttpResponseBadRequest('Not JSON.')
    kind, payload = event.get('event', ''), event.get('payload', {}) or {}
    payment = ((payload.get('payment') or {}).get('entity')) or {}
    if kind in ('payment.captured', 'order.paid') and payment.get('order_id'):
        services.credit_order(payment['order_id'], payment.get('id', ''), payment.get('amount', 0), payment.get('status', ''),
                              'webhook %s' % kind)
    elif kind == 'payment.failed' and payment.get('order_id'):
        services.fail_order(payment['order_id'], (payment.get('error_description') or 'Payment failed')[:300])
    elif kind in ('refund.processed', 'refund.created'):
        refund = ((payload.get('refund') or {}).get('entity')) or {}
        receipt = Receipt.objects.filter(mode=Receipt.ONLINE, reference=refund.get('payment_id') or '-').first()
        if receipt is not None and refund.get('id') and refund.get('status') in ('processed', 'pending', 'created'):
            try:
                services.record_refund(receipt, int(refund.get('amount', 0)), refund_id=refund['id'],
                                       reason='Razorpay refund (%s)' % refund.get('status'))
            except FeeError:
                logger.warning('A Razorpay refund could not be recorded against its receipt.')
    return HttpResponse('ok')


# --- refunds and reconciliation ------------------------------------------------------------------------------------------

@admin_only
@require_POST
def refund(request, pk):
    receipt = get_object_or_404(Receipt, pk=pk)
    form = RefundForm(request.POST, prefix='refund')
    if not form.is_valid():
        messages.error(request, '; '.join(e for errs in form.errors.values() for e in errs))
        return redirect('fees_receipt', pk)
    data = form.cleaned_data
    try:
        services.record_refund(receipt, data['amount'], user=request.user, reference=data['reference'], reason=data['reason'])
    except FeeError as error:
        messages.error(request, str(error))
        return redirect('fees_receipt', pk)
    messages.success(request, 'Refund recorded.')
    return redirect('fees_receipt', pk)


@admin_only
@require_GET
def reconcile(request):
    today = timezone.localdate()
    try:
        start = datetime.date.fromisoformat(request.GET.get('from') or (today - datetime.timedelta(days=7)).isoformat())
        end = datetime.date.fromisoformat(request.GET.get('to') or today.isoformat())
    except ValueError:
        raise Http404('Unknown date.') from None
    result, error = None, None
    if end < start or (end - start).days > 31:
        error = 'Choose a range of at most 31 days.'
    else:
        try:
            result = services.reconcile(start, end)
        except razorpay.RazorpayError as exc:
            error = str(exc)
    problems = OnlineOrder.objects.filter(status=OnlineOrder.MISMATCH).select_related('student__admin')
    excess = Receipt.objects.filter(mode=Receipt.ONLINE, excess__gt=0).select_related('student__admin')
    return render(request, 'fees/reconcile.html', {'start': start, 'end': end, 'result': result, 'error': error,
                                                   'problems': problems, 'excess': excess, 'page_title': 'Razorpay reconciliation'})
