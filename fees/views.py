"""Fees pages: the fees desk (Accounts and the college admin), reports (also Management, read-only), the student's own fees.

Who may do what is in docs/FEES_ACCEPTANCE.md ("Who sees what"). Every view declares its roles; money is never a float.
"""
import datetime
import io
from decimal import Decimal

from django.contrib import messages
from django.db import connection, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook

from academics.models import Batch, Programme, Section
from audit_trail.export import log_export
from bulk_import.services import safe_cell
from dashboard.forms import ManagementUserForm
from main_app.access import ACCOUNTS, COLLEGE_ADMIN, MANAGEMENT, STUDENT, role_required
from main_app.models import CustomUser, Student

from . import services
from .forms import (
    ConcessionForm,
    HeadForm,
    InstalmentForm,
    PaymentForm,
    ReasonForm,
    SettingsForm,
    StructureForm,
    WaiverForm,
)
from .models import (
    Concession,
    FeeHead,
    FeeSettings,
    FeeStructure,
    Instalment,
    InstalmentAmount,
    OptionalHead,
    Receipt,
    rupees,
)
from .online_views import AmountForm, RefundForm
from .services import FeeError

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
desk = role_required(COLLEGE_ADMIN, ACCOUNTS, strict=True)  # runs fees day to day
admin_only = role_required(COLLEGE_ADMIN, strict=True)  # keys, approvals, waivers, cancellations, Accounts users
can_look = role_required(COLLEGE_ADMIN, ACCOUNTS, MANAGEMENT, strict=True)  # reports and receipts (Management read-only)
student_only = role_required(STUDENT, strict=True)


def _as_rupees(paise):
    return (Decimal(paise) / 100) if paise else None


def _fail(request, error, to, *args):
    messages.error(request, str(error))
    return redirect(to, *args)


# --- the desk ---------------------------------------------------------------------------------------------------------

@desk
@require_GET
def fees_home(request):
    q = (request.GET.get('q') or '').strip()
    found = []
    if q:
        found = (Student.objects.select_related('admin', 'section__batch__programme')
                 .filter(Q(roll_number__iexact=q) | Q(admin__first_name__icontains=q) | Q(admin__last_name__icontains=q)
                         | Q(admin__email__iexact=q)).order_by('roll_number', 'pk')[:30])
    pending = Concession.objects.filter(status=Concession.REQUESTED).count()
    cheques = Receipt.objects.filter(status=Receipt.PENDING).count()
    return render(request, 'fees/home.html', {'q': q, 'found': found, 'pending_concessions': pending, 'pending_cheques': cheques,
                                              'page_title': 'Fees desk'})


@desk
def heads(request):
    form = HeadForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Fee head added.')
        return redirect('fees_heads')
    return render(request, 'fees/heads.html', {'form': form, 'heads': FeeHead.objects.all(), 'page_title': 'Fee heads'})


@desk
def head_edit(request, pk):
    head = get_object_or_404(FeeHead, pk=pk)
    form = HeadForm(request.POST or None, instance=head)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Saved.')
        return redirect('fees_heads')
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Edit fee head %s' % head.name, 'back_href': reverse('fees_heads')})


@desk
@require_GET
def structures(request):
    rows = FeeStructure.objects.select_related('batch__programme').prefetch_related('instalments')
    return render(request, 'fees/structures.html', {'structures': rows, 'page_title': 'Fee structures'})


def _save_structure(structure, data):
    structure.name, structure.batch = data['name'], data['batch']
    structure.fine_kind, structure.fine_amount, structure.fine_cap = data['fine_kind'], data['fine_amount'], data['fine_cap']
    structure.save()
    return structure


@desk
def structure_add(request):
    form = StructureForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        structure = _save_structure(FeeStructure(), form.cleaned_data)
        messages.success(request, 'Structure created. Now add its instalments.')
        return redirect('fees_structure', structure.pk)
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'New fee structure', 'back_href': reverse('fees_structures')})


@desk
def structure_edit(request, pk):
    structure = get_object_or_404(FeeStructure, pk=pk)
    initial = {'name': structure.name, 'batch': structure.batch_id, 'fine_kind': structure.fine_kind,
               'fine_amount': _as_rupees(structure.fine_amount), 'fine_cap': _as_rupees(structure.fine_cap)}
    form = StructureForm(request.POST or None, initial=initial, structure=structure)
    if services.charged_instalment_ids(structure):
        form.fields['batch'].disabled = True
    if request.method == 'POST' and form.is_valid():
        _save_structure(structure, form.cleaned_data)
        messages.success(request, 'Saved. A new fine rule applies to fines not yet paid.')
        return redirect('fees_structure', structure.pk)
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Edit %s' % structure.name, 'back_href': reverse('fees_structures')})


@desk
@require_GET
def structure_detail(request, pk):
    structure = get_object_or_404(FeeStructure.objects.select_related('batch__programme'), pk=pk)
    locked = services.charged_instalment_ids(structure)
    instalments = []
    for inst in structure.instalments.prefetch_related('amounts__head'):
        instalments.append({'obj': inst, 'amounts': list(inst.amounts.all()), 'total': sum(a.amount for a in inst.amounts.all()),
                            'locked': inst.pk in locked})
    students = services.students_of_structure(structure).count()
    return render(request, 'fees/structure.html', {'structure': structure, 'instalments': instalments, 'students': students,
                                                   'page_title': structure.name})


def _instalment_form(request, structure, instalment=None):
    current = {a.head_id: _as_rupees(a.amount) for a in instalment.amounts.all()} if instalment else {}
    initial = {'name': instalment.name, 'due_date': instalment.due_date} if instalment else {}
    return InstalmentForm(request.POST or None, heads=FeeHead.objects.all(), initial_amounts=current, initial=initial)


@transaction.atomic
def _save_instalment(structure, form, instalment=None):
    if instalment is None:
        number = (structure.instalments.order_by('-number').values_list('number', flat=True).first() or 0) + 1
        instalment = Instalment(structure=structure, number=number)
    instalment.name, instalment.due_date = form.cleaned_data['name'], form.cleaned_data['due_date']
    instalment.save()
    for head, amount in form.amounts().items():
        row = InstalmentAmount.objects.filter(instalment=instalment, head=head).first()
        if amount and row:
            row.amount = amount
            row.save()
        elif amount:
            InstalmentAmount.objects.create(instalment=instalment, head=head, amount=amount)
        elif row:
            row.delete()
    return instalment


@desk
def instalment_add(request, pk):
    structure = get_object_or_404(FeeStructure, pk=pk)
    form = _instalment_form(request, structure)
    if request.method == 'POST' and form.is_valid():
        _save_instalment(structure, form)
        messages.success(request, 'Instalment added.')
        return redirect('fees_structure', structure.pk)
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Add an instalment to %s' % structure.name,
                                              'back_href': reverse('fees_structure', args=[structure.pk])})


@desk
def instalment_edit(request, pk):
    instalment = get_object_or_404(Instalment.objects.select_related('structure'), pk=pk)
    structure = instalment.structure
    if instalment.is_opening:
        messages.error(request, 'An opening balance comes from an import. Roll the import back and import a corrected file instead.')
        return redirect('fees_structure', structure.pk)
    if instalment.pk in services.charged_instalment_ids(structure):
        messages.error(request, 'Students have already been charged for this instalment, so its amounts can no longer change. '
                                'Give a concession to a student, or add a new instalment.')
        return redirect('fees_structure', structure.pk)
    form = _instalment_form(request, structure, instalment)
    if request.method == 'POST' and form.is_valid():
        _save_instalment(structure, form, instalment)
        messages.success(request, 'Saved.')
        return redirect('fees_structure', structure.pk)
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Edit %s' % instalment, 'back_href': reverse('fees_structure', args=[structure.pk])})


@desk
@require_POST
def structure_charge(request, pk):
    structure = get_object_or_404(FeeStructure, pk=pk)
    added = services.apply_structure(structure, request.user)
    messages.success(request, '%d charges added. Students already charged were left as they were.' % added if added
                     else 'Nothing to add: every student of this batch is already charged for every instalment.')
    return redirect('fees_structure', structure.pk)


# --- one student's account (the counter) -------------------------------------------------------------------------------

def _account_context(student, **extra):
    dues = services.dues_for(student)
    try:
        structure = student.section.batch.fee_structure if student.section_id else None
    except FeeStructure.DoesNotExist:
        structure = None
    context = {
        'student': student, 'dues': dues, 'structure': structure,
        'total_due': sum(d.total_due for d in dues),
        'overdue': sum(d.total_due for d in dues if d.instalment.due_date < timezone.localdate()),
        'pending_clearance': services.pending_clearance(student),
        'receipts': student.receipts.order_by('-created_at')[:20],
        'concessions': student.concessions.select_related('head', 'instalment'),
        'optional_heads': FeeHead.objects.filter(optional=True),
        'assigned': set(OptionalHead.objects.filter(student=student).values_list('head_id', flat=True)),
        'today': timezone.localdate(), 'page_title': 'Fees: %s' % student,
        'links': student.pay_links.filter(used_at__isnull=True, expires_at__gt=timezone.now())[:3],
    }
    context.update(extra)
    return context


@desk
def student_account(request, pk):
    student = get_object_or_404(Student.objects.select_related('admin', 'section__batch__programme'), pk=pk)
    context = _account_context(student)
    instalments = [d.instalment for d in context['dues']]
    context.update(pay_form=PaymentForm(prefix='pay'), concession_form=ConcessionForm(structure=context['structure'], prefix='con'),
                   waiver_form=WaiverForm(instalments=instalments, prefix='waive'))
    return render(request, 'fees/account.html', context)


@desk
@require_POST
def student_pay(request, pk):
    student = get_object_or_404(Student, pk=pk)
    form = PaymentForm(request.POST, prefix='pay')
    if not form.is_valid():
        return _fail(request, '; '.join(e for errs in form.errors.values() for e in errs), 'fees_student', pk)
    data = form.cleaned_data
    try:
        receipt = services.record_payment(student, data['amount'], data['mode'], data['paid_on'], request.user, data['reference'])
    except FeeError as error:
        return _fail(request, error, 'fees_student', pk)
    messages.success(request, 'Receipt %s for Rs %s.' % (receipt.display_number, rupees(receipt.amount)))
    return redirect('fees_receipt', receipt.pk)


@desk
@require_POST
def student_optional(request, pk):
    student = get_object_or_404(Student, pk=pk)
    head = get_object_or_404(FeeHead, pk=request.POST.get('head'), optional=True)
    if request.POST.get('on') == '1':
        OptionalHead.objects.get_or_create(student=student, head=head)
        messages.success(request, '%s assigned. Charge the structure again to add it to this student\'s dues.' % head.name)
    else:
        row = OptionalHead.objects.filter(student=student, head=head).first()
        if row:
            row.delete()
        messages.success(request, '%s removed for future charges. Charges already made stay; use a concession to cancel them.' % head.name)
    return redirect('fees_student', pk)


@desk
@require_POST
def student_charge(request, pk):
    student = get_object_or_404(Student.objects.select_related('section__batch'), pk=pk)
    structure = FeeStructure.objects.filter(batch_id=getattr(student.section, 'batch_id', None)).first()
    if structure is None:
        return _fail(request, "This student's batch has no fee structure.", 'fees_student', pk)
    added = services.apply_structure(structure, request.user, students=[student])
    messages.success(request, '%d charges added.' % added if added else 'Nothing new to charge.')
    return redirect('fees_student', pk)


@desk
@require_POST
def concession_add(request, pk):
    student = get_object_or_404(Student.objects.select_related('section__batch'), pk=pk)
    structure = FeeStructure.objects.filter(batch_id=getattr(student.section, 'batch_id', None)).first()
    form = ConcessionForm(request.POST, structure=structure, prefix='con')
    if not form.is_valid():
        return _fail(request, '; '.join(e for errs in form.errors.values() for e in errs), 'fees_student', pk)
    data = form.cleaned_data
    is_admin = request.user.user_type == COLLEGE_ADMIN
    services.request_concession(student, request.user, approve=is_admin, head=data['head'], instalment=data['instalment'],
                                kind=data['kind'], percent=data['percent'], amount=data['amount'], reason=data['reason'],
                                note=data['note'])
    messages.success(request, 'Concession approved and applied.' if is_admin else 'Concession sent to the college admin for approval.')
    return redirect('fees_student', pk)


@desk
@require_GET
def concessions(request):
    rows = Concession.objects.select_related('student__admin', 'head', 'instalment', 'requested_by', 'decided_by')
    status = request.GET.get('status', Concession.REQUESTED)
    if status in dict(Concession.STATUSES):
        rows = rows.filter(status=status)
    return render(request, 'fees/concessions.html', {'rows': rows[:200], 'status': status, 'statuses': Concession.STATUSES,
                                                     'page_title': 'Concessions'})


@admin_only
@require_POST
def concession_decide(request, pk):
    concession = get_object_or_404(Concession, pk=pk)
    try:
        services.decide_concession(concession, request.user, approve=request.POST.get('approve') == '1')
    except FeeError as error:
        return _fail(request, error, 'fees_concessions')
    messages.success(request, 'Decision saved.')
    return redirect('fees_concessions')


@admin_only
@require_POST
def student_waive(request, pk):
    student = get_object_or_404(Student, pk=pk)
    form = WaiverForm(request.POST, instalments=[d.instalment for d in services.dues_for(student)], prefix='waive')
    if not form.is_valid():
        return _fail(request, '; '.join(e for errs in form.errors.values() for e in errs), 'fees_student', pk)
    try:
        services.waive_fine(student, form.cleaned_data['instalment'], form.cleaned_data['amount'], request.user, form.cleaned_data['note'])
    except FeeError as error:
        return _fail(request, error, 'fees_student', pk)
    messages.success(request, 'Fine waived.')
    return redirect('fees_student', pk)


# --- receipts -----------------------------------------------------------------------------------------------------------

def _receipt_for(request, pk):
    receipt = get_object_or_404(Receipt.objects.select_related('student__admin', 'student__section__batch__programme', 'received_by'), pk=pk)
    if request.user.user_type == STUDENT and receipt.student.admin_id != request.user.pk:
        raise Http404('No such receipt.')
    return receipt


@role_required(COLLEGE_ADMIN, ACCOUNTS, MANAGEMENT, STUDENT, strict=True)
@require_GET
def receipt(request, pk):
    receipt = _receipt_for(request, pk)
    lines = {}
    for entry in (receipt.entries.filter(reverses__isnull=True, kind='payment').exclude(note__startswith='Refund')
                  .select_related('instalment', 'head')):
        key = (entry.instalment.name, entry.head.name if entry.head else 'Late fine')
        lines[key] = lines.get(key, 0) - entry.amount
    settings = FeeSettings.current()
    return render(request, 'fees/receipt.html', {
        'receipt': receipt, 'lines': [(k[0], k[1], v) for k, v in lines.items()], 'college': connection.tenant.name,
        'address': settings.college_address, 'waived': services.waivers_for_receipt(receipt),
        'balance_after': sum(d.total_due for d in services.dues_for(receipt.student)),
        'refunds': receipt.refunds.all(), 'refund_form': RefundForm(prefix='refund'),
        'page_title': 'Receipt %s' % receipt.display_number})


@desk
@require_POST
def receipt_clear(request, pk):
    try:
        services.mark_cleared(get_object_or_404(Receipt, pk=pk), request.user)
    except FeeError as error:
        return _fail(request, error, 'fees_receipt', pk)
    messages.success(request, 'Marked cleared.')
    return redirect('fees_receipt', pk)


@desk
@require_POST
def receipt_bounce(request, pk):
    form = ReasonForm(request.POST)
    try:
        services.mark_bounced(get_object_or_404(Receipt, pk=pk), request.user, form.data.get('note', ''))
    except FeeError as error:
        return _fail(request, error, 'fees_receipt', pk)
    messages.success(request, 'Marked bounced. The amount is due again, and the late fine runs again.')
    return redirect('fees_receipt', pk)


@admin_only
@require_POST
def receipt_cancel(request, pk):
    form = ReasonForm(request.POST)
    try:
        services.cancel_receipt(get_object_or_404(Receipt, pk=pk), request.user, form.data.get('note', ''))
    except FeeError as error:
        return _fail(request, error, 'fees_receipt', pk)
    messages.success(request, 'Receipt cancelled. Its number stays used.')
    return redirect('fees_receipt', pk)


@desk
@require_GET
def pending_cheques(request):
    rows = Receipt.objects.filter(status=Receipt.PENDING).select_related('student__admin').order_by('paid_on', 'number')
    return render(request, 'fees/cheques.html', {'rows': rows, 'page_title': 'Cheques and DDs waiting for clearance'})


# --- reports --------------------------------------------------------------------------------------------------------------

def _int_or_none(value):
    try:
        return int(value) if value not in (None, '') else None
    except (TypeError, ValueError):
        raise Http404('Unknown filter value.') from None


@can_look
@require_GET
def dues_report(request):
    filters = {k: _int_or_none(request.GET.get(k)) for k in ('programme', 'batch', 'section', 'head')}
    overdue = request.GET.get('overdue') == '1'
    rows, totals = services.dues_report(overdue_only=overdue, **filters)
    if request.GET.get('format') == 'xlsx':
        book = Workbook()
        sheet = book.active
        sheet.title = 'Dues'
        sheet.append(['Roll number', 'Name', 'Programme', 'Section', 'Charged', 'Concession', 'Paid', 'Due', 'Overdue', 'Fine today'])
        for r in rows:
            s = r['student']
            sheet.append([safe_cell(s.roll_number), safe_cell(str(s)), safe_cell(str(s.section.batch.programme) if s.section_id else ''),
                          safe_cell(str(s.section) if s.section_id else '')] +
                         [Decimal(r[k]) / 100 for k in ('charged', 'concession', 'paid', 'due', 'overdue', 'fine')])
        buffer = io.BytesIO()
        book.save(buffer)
        log_export('fees.DuesReport', 'Excel export of fee dues', {k: [None, v] for k, v in filters.items() if v} | (
            {'overdue': [None, True]} if overdue else {}))
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response['Content-Disposition'] = 'attachment; filename="fee_dues.xlsx"'
        return response
    return render(request, 'fees/dues.html', {
        'rows': rows, 'totals': totals, 'filters': filters, 'overdue': overdue,
        'programmes': Programme.objects.order_by('name'), 'batches': Batch.objects.select_related('programme'),
        'sections': Section.objects.select_related('batch__programme'), 'heads': FeeHead.objects.all(),
        'query': request.GET.urlencode(), 'page_title': 'Fee dues'})


@can_look
@require_GET
def day_report(request):
    try:
        day = datetime.date.fromisoformat(request.GET.get('date') or timezone.localdate().isoformat())
    except ValueError:
        raise Http404('Unknown date.') from None
    data = services.day_collection(day)
    return render(request, 'fees/day.html', dict(data, day=day, page_title='Day-end collection'))


# --- the student -----------------------------------------------------------------------------------------------------------

@student_only
@require_GET
def my_fees(request):
    student = get_object_or_404(Student.objects.select_related('admin', 'section__batch'), admin=request.user)
    from . import razorpay
    return render(request, 'fees/mine.html', _account_context(student, page_title='My fees', online=razorpay.configured(),
                                                              online_form=AmountForm(initial={'amount': None})))


# --- settings and Accounts users (college admin) ---------------------------------------------------------------------------

@admin_only
def fee_settings(request):
    form = SettingsForm(request.POST or None, instance=FeeSettings.current())
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Saved. New receipts use these details.')
        return redirect('fees_settings')
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Receipt settings', 'back_href': reverse('fees_home')})


def _accounts_users():
    return CustomUser.objects.filter(user_type=CustomUser.ACCOUNTS).order_by('last_name', 'first_name', 'pk')


@admin_only
@require_GET
def accounts_users(request):
    return render(request, 'fees/users.html', {'users': _accounts_users(), 'page_title': 'Accounts users'})


@admin_only
def accounts_user_add(request):
    form = ManagementUserForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        CustomUser.objects.create_user(data['email'], data['password'], user_type=CustomUser.ACCOUNTS, first_name=data['first_name'],
                                       last_name=data['last_name'], phone=data['phone'])
        messages.success(request, 'Accounts user added.')
        return redirect('fees_users')
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Add an Accounts user', 'back_href': reverse('fees_users')})


@admin_only
def accounts_user_edit(request, pk):
    user = get_object_or_404(_accounts_users(), pk=pk)
    initial = {'first_name': user.first_name, 'last_name': user.last_name, 'email': user.email, 'phone': user.phone}
    form = ManagementUserForm(request.POST or None, initial=initial, user=user)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        user.first_name, user.last_name, user.email, user.phone = data['first_name'], data['last_name'], data['email'], data['phone']
        if data['password']:
            user.set_password(data['password'])
        user.save()
        messages.success(request, 'Saved.')
        return redirect('fees_users')
    return render(request, 'fees/form.html', {'form': form, 'page_title': 'Edit an Accounts user', 'back_href': reverse('fees_users')})


@admin_only
@require_POST
def accounts_user_active(request, pk):
    user = get_object_or_404(_accounts_users(), pk=pk)
    user.is_active = request.POST.get('active') == '1'
    user.save()
    messages.success(request, 'Activated.' if user.is_active else 'Deactivated: this person can no longer sign in.')
    return redirect('fees_users')
