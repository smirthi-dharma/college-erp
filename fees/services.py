"""The fee rules: charging, concessions, dues, late fines, allocating a payment, receipts, reversals.

All amounts are paise (int). Every write happens inside a transaction and leaves only new ledger rows behind.
Rules (docs/FEES_ACCEPTANCE.md):
* D6  a late fine is worked out when shown and frozen into the ledger only when (part of) it is paid. It runs only while
      some of the instalment's fees are unpaid. Waived fine is subtracted.
* D7  a payment goes to the oldest due instalment first; within an instalment the fine first, then heads in head order.
* D11 receipt numbers: per college, per financial year (April-March), no gaps.
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from audit_trail.bulk import bulk_create_audited
from main_app.models import Student

from .models import (
    Concession,
    FeeSettings,
    Instalment,
    InstalmentAmount,
    LedgerEntry,
    OptionalHead,
    Receipt,
    ReceiptCounter,
)

L = LedgerEntry


class FeeError(Exception):
    """A request the rules refuse; the message is shown to the user as is."""


def financial_year(day):
    start = day.year if day.month >= 4 else day.year - 1
    return '%d-%02d' % (start, (start + 1) % 100)


def to_paise(rupees_value):
    """Decimal('123.45') -> 12345. Never goes through float."""
    return int((Decimal(rupees_value) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


# --- charging -------------------------------------------------------------------------------------------------------

def students_of_structure(structure):
    return Student.objects.filter(section__batch_id=structure.batch_id)


def charged_instalment_ids(structure):
    return set(L.objects.filter(instalment__structure=structure, kind=L.CHARGE).values_list('instalment_id', flat=True).distinct())


@transaction.atomic
def apply_structure(structure, user, students=None):
    """Charge every student of the batch for every instalment and head they are not yet charged for. Idempotent.

    Mandatory heads go to everyone; optional heads only to students they are assigned to. Approved concessions are applied
    to the new charges. Returns the number of charge rows added.
    """
    students = list(students if students is not None else students_of_structure(structure))
    amounts = list(InstalmentAmount.objects.filter(instalment__structure=structure, instalment__is_opening=False)
                   .select_related('instalment', 'head'))
    existing = set(L.objects.filter(instalment__structure=structure, kind=L.CHARGE, student__in=students, reverses__isnull=True)
                   .values_list('student_id', 'instalment_id', 'head_id'))
    optional = set(OptionalHead.objects.filter(student__in=students).values_list('student_id', 'head_id'))
    now, today = timezone.now(), timezone.localdate()
    new = []
    for student in students:
        for row in amounts:
            if row.head.optional and (student.pk, row.head_id) not in optional:
                continue
            if (student.pk, row.instalment_id, row.head_id) in existing or not row.amount:
                continue
            new.append(L(student=student, instalment=row.instalment, head=row.head, kind=L.CHARGE, amount=row.amount,
                         on_date=today, created_by=user, created_at=now, note='Fee structure %s' % structure.name))
    bulk_create_audited(L, new)
    for concession in Concession.objects.filter(student__in=students, status=Concession.APPROVED):
        apply_concession(concession, user)
    return len(new)


# --- concessions ----------------------------------------------------------------------------------------------------

@transaction.atomic
def apply_concession(concession, user):
    """Add the concession's ledger rows for every matching charge that does not have them yet. Never more than the charge."""
    charges = L.objects.filter(student_id=concession.student_id, kind=L.CHARGE, reverses__isnull=True, reversed_by__isnull=True,
                               instalment__is_opening=False)  # carried-over dues are already net of any old concession
    if concession.head_id:
        charges = charges.filter(head_id=concession.head_id)
    if concession.instalment_id:
        charges = charges.filter(instalment_id=concession.instalment_id)
    done = set(concession.entries.values_list('instalment_id', 'head_id'))
    already = defaultdict(int)
    for row in L.objects.filter(student_id=concession.student_id, kind=L.CONCESSION).values('instalment_id', 'head_id').annotate(t=Sum('amount')):
        already[(row['instalment_id'], row['head_id'])] = -row['t']
    added = 0
    for charge in charges:
        key = (charge.instalment_id, charge.head_id)
        if key in done:
            continue
        if concession.kind == Concession.PERCENT:
            off = int((Decimal(charge.amount) * concession.percent / 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        else:
            off = concession.amount or 0
        off = min(off, charge.amount - already[key])
        if off <= 0:
            continue
        L.objects.create(student_id=concession.student_id, instalment_id=charge.instalment_id, head_id=charge.head_id,
                         kind=L.CONCESSION, amount=-off, concession=concession, created_by=user,
                         note='%s (%s)' % (concession.describe(), concession.get_reason_display()))
        already[key] += off
        added += 1
    return added


@transaction.atomic
def request_concession(student, user, approve, **fields):
    concession = Concession.objects.create(student=student, requested_by=user, **fields)
    if approve:
        decide_concession(concession, user, approve=True)
    return concession


@transaction.atomic
def decide_concession(concession, user, approve):
    concession = Concession.objects.select_for_update().get(pk=concession.pk)
    if concession.status != Concession.REQUESTED:
        raise FeeError('This concession was already decided.')
    concession.status = Concession.APPROVED if approve else Concession.REJECTED
    concession.decided_by, concession.decided_at = user, timezone.now()
    concession.save()
    if approve:
        apply_concession(concession, user)
    return concession


# --- dues -----------------------------------------------------------------------------------------------------------

@dataclass
class InstalmentDue:
    instalment: Instalment
    heads: dict = field(default_factory=dict)  # FeeHead -> {'charged', 'concession', 'paid', 'due'}
    fine_frozen: int = 0  # net fine in the ledger (frozen when paid; reversed with a bounced cheque)
    fine_paid: int = 0
    waived: int = 0
    fine_pending: int = 0  # fine owed today on top of the ledger

    @property
    def principal_due(self):
        return sum(h['due'] for h in self.heads.values())

    @property
    def fine_due(self):
        return self.fine_frozen - self.fine_paid + self.fine_pending

    @property
    def total_due(self):
        return self.principal_due + self.fine_due

    @property
    def charged(self):
        return sum(h['charged'] for h in self.heads.values())

    @property
    def concession(self):
        return sum(h['concession'] for h in self.heads.values())

    @property
    def paid(self):
        return sum(h['paid'] for h in self.heads.values()) + self.fine_paid


def _sums(student_ids):
    """One query: ledger totals by student, instalment, head and kind."""
    return (L.objects.filter(student_id__in=student_ids)
            .values('student_id', 'instalment_id', 'head_id', 'kind').annotate(total=Sum('amount')))


def dues_for_students(student_ids, day=None, head_id=None):
    """{student_id: [InstalmentDue, ...]} oldest instalment first, with fines as on `day`. A fixed number of queries."""
    from .models import FeeHead
    day = day or timezone.localdate()
    student_ids = list(student_ids)
    rows = list(_sums(student_ids))
    instalments = {i.pk: i for i in Instalment.objects.filter(pk__in={r['instalment_id'] for r in rows}).select_related('structure')}
    heads = {h.pk: h for h in FeeHead.objects.all()}
    per = defaultdict(dict)
    for r in rows:
        inst = instalments[r['instalment_id']]
        due = per[r['student_id']].setdefault(inst.pk, InstalmentDue(inst))
        total, kind = r['total'] or 0, r['kind']
        if r['head_id'] is None:
            if kind == L.FINE:
                due.fine_frozen += total
            elif kind == L.PAYMENT:
                due.fine_paid += -total
            elif kind == L.WAIVER:
                due.waived += total
            continue
        h = due.heads.setdefault(heads[r['head_id']], {'charged': 0, 'concession': 0, 'paid': 0, 'due': 0})
        if kind == L.CHARGE:
            h['charged'] += total
        elif kind == L.CONCESSION:
            h['concession'] += -total
        elif kind == L.PAYMENT:
            h['paid'] += -total
        h['due'] = h['charged'] - h['concession'] - h['paid']
    result = {}
    for sid in student_ids:
        items = sorted(per.get(sid, {}).values(), key=lambda d: (d.instalment.due_date, d.instalment.structure_id, d.instalment.number))
        for d in items:
            if d.principal_due > 0 and d.instalment.charges_fine:
                accrued = d.instalment.structure.fine_on(d.instalment.due_date, day)
                d.fine_pending = max(0, accrued - d.fine_frozen - d.waived)
            if head_id is not None:
                d.heads = {h: v for h, v in d.heads.items() if h.pk == head_id}
        result[sid] = items
    return result


def dues_for(student, day=None):
    return dues_for_students([student.pk], day)[student.pk]


def pending_clearance(student):
    """Money on cheques / DDs not yet cleared (paise)."""
    return sum(r.amount for r in student.receipts.filter(status=Receipt.PENDING))


def balance(student):
    """The ledger balance (unfrozen fines are not in it)."""
    return L.objects.filter(student=student, kind__in=L.BALANCE_KINDS).aggregate(t=Sum('amount'))['t'] or 0


# --- payments -------------------------------------------------------------------------------------------------------

def allocate(dues, amount):
    """[(instalment, head or None, paise)] for `amount` under rule D7. None for the head means the fine."""
    parts, left = [], amount
    for d in dues:
        if left <= 0:
            break
        fine = d.fine_due
        if fine > 0:
            take = min(fine, left)
            parts.append((d.instalment, None, take))
            left -= take
        for head in sorted(d.heads, key=lambda h: (h.order, h.name)):
            due = d.heads[head]['due']
            if left <= 0 or due <= 0:
                continue
            take = min(due, left)
            parts.append((d.instalment, head, take))
            left -= take
    if left > 0:
        raise FeeError('That is more than everything this student owes (Rs %s more). Take only the amount due.' % _r(left))
    return parts


def _r(paise):
    from .models import rupees
    return rupees(paise)


def _next_number(day):
    year = financial_year(day)
    counter, _ = ReceiptCounter.objects.select_for_update().get_or_create(financial_year=year)
    counter.last += 1
    counter.save()
    return year, counter.last


@transaction.atomic
def record_payment(student, amount, mode, paid_on, user, reference=''):
    """Take a counter payment: allocate it, freeze the fines it pays, number a receipt. Returns the Receipt."""
    if amount <= 0:
        raise FeeError('Enter an amount above zero.')
    if paid_on > timezone.localdate():
        raise FeeError('The payment date cannot be in the future.')
    if mode not in dict(Receipt.COUNTER_MODES):
        raise FeeError('Choose how the money was paid.')
    reference = (reference or '').strip()
    if mode in Receipt.NEEDS_REFERENCE and not reference:
        raise FeeError('Enter the cheque, DD or transaction reference number.')
    Student.objects.select_for_update().filter(pk=student.pk).first()  # one payment per student at a time
    parts = allocate(dues_for(student, paid_on), amount)
    return _issue_receipt(student, parts, amount, mode, reference, paid_on, user,
                          Receipt.PENDING if mode in Receipt.NEEDS_CLEARANCE else Receipt.CLEARED)


def _issue_receipt(student, parts, amount, mode, reference, paid_on, user, status, excess=0):
    year, number = _next_number(paid_on)
    receipt = Receipt.objects.create(
        financial_year=year, number=number, prefix=FeeSettings.current().receipt_prefix, student=student, mode=mode,
        reference=reference, amount=amount, excess=excess, paid_on=paid_on, received_by=user, status=status)
    now, rows = timezone.now(), []
    for instalment, head, paise in parts:
        common = dict(student=student, instalment=instalment, receipt=receipt, on_date=paid_on, created_by=user, created_at=now)
        if head is None:
            frozen = _fine_frozen_unpaid(student, instalment)
            to_freeze = max(0, paise - frozen)
            if to_freeze:
                rows.append(L(kind=L.FINE, amount=to_freeze, note='Late fine', **common))
        rows.append(L(kind=L.PAYMENT, head=head, amount=-paise, **common))
    bulk_create_audited(L, rows)
    return receipt


def _fine_frozen_unpaid(student, instalment):
    """Fine already in the ledger and not yet paid (for example after a part payment of a fine)."""
    agg = L.objects.filter(student=student, instalment=instalment, head__isnull=True, kind__in=(L.FINE, L.PAYMENT)).aggregate(t=Sum('amount'))
    return max(0, agg['t'] or 0)


@transaction.atomic
def _reverse_receipt(receipt, user, status, note):
    rows, now = [], timezone.now()
    for entry in receipt.entries.filter(reverses__isnull=True, reversed_by__isnull=True):
        rows.append(L(student_id=entry.student_id, instalment_id=entry.instalment_id, head_id=entry.head_id, kind=entry.kind,
                      amount=-entry.amount, receipt=receipt, reverses=entry, on_date=timezone.localdate(), created_by=user,
                      created_at=now, note='%s: %s' % (dict(Receipt.STATUSES)[status], note)))
    bulk_create_audited(L, rows)
    receipt.status, receipt.status_note = status, note
    receipt.save()
    return receipt


def _locked(receipt):
    return Receipt.objects.select_for_update().get(pk=receipt.pk)


@transaction.atomic
def mark_cleared(receipt, user):
    receipt = _locked(receipt)
    if receipt.status != Receipt.PENDING:
        raise FeeError('Only a cheque or DD waiting for clearance can be marked cleared.')
    receipt.status, receipt.status_note = Receipt.CLEARED, 'Cleared'
    receipt.save()
    return receipt


@transaction.atomic
def mark_bounced(receipt, user, note):
    receipt = _locked(receipt)
    if receipt.status != Receipt.PENDING:
        raise FeeError('Only a cheque or DD waiting for clearance can bounce.')
    if not (note or '').strip():
        raise FeeError('Say why (for example "insufficient funds").')
    return _reverse_receipt(receipt, user, Receipt.BOUNCED, note.strip())


@transaction.atomic
def cancel_receipt(receipt, user, note):
    receipt = _locked(receipt)
    if receipt.mode == Receipt.ONLINE:
        raise FeeError('An online payment cannot be cancelled here. Refund it in the Razorpay dashboard; the refund is then recorded here.')
    if receipt.status not in (Receipt.CLEARED, Receipt.PENDING):
        raise FeeError('This receipt is already %s.' % receipt.get_status_display().lower())
    if not (note or '').strip():
        raise FeeError('A reason is required to cancel a receipt.')
    return _reverse_receipt(receipt, user, Receipt.CANCELLED, note.strip())


@transaction.atomic
def waive_fine(student, instalment, amount, user, note, day=None):
    if not (note or '').strip():
        raise FeeError('A reason is required to waive a fine.')
    due = next((d for d in dues_for(student, day) if d.instalment.pk == instalment.pk), None)
    pending = due.fine_pending if due else 0
    if amount <= 0 or amount > pending:
        raise FeeError('You can waive up to Rs %s of fine on this instalment today.' % _r(pending))
    return L.objects.create(student=student, instalment=instalment, kind=L.WAIVER, amount=amount, created_by=user, note=note.strip())


def waivers_for_receipt(receipt):
    """Fine waived on the receipt's instalments since the student's previous receipt (shown on the receipt)."""
    previous = (Receipt.objects.filter(student_id=receipt.student_id, created_at__lt=receipt.created_at)
                .order_by('-created_at').values_list('created_at', flat=True).first())
    rows = L.objects.filter(student_id=receipt.student_id, kind=L.WAIVER, created_at__lte=receipt.created_at,
                            instalment_id__in=receipt.entries.values('instalment_id'))
    if previous:
        rows = rows.filter(created_at__gt=previous)
    return rows.aggregate(t=Sum('amount'))['t'] or 0


# --- reports --------------------------------------------------------------------------------------------------------

def dues_report(day=None, programme=None, batch=None, section=None, head=None, overdue_only=False):
    """One row per student with charges. A fixed number of queries whatever the number of students."""
    day = day or timezone.localdate()
    students = Student.objects.filter(pk__in=L.objects.values('student_id')).select_related(
        'admin', 'section__batch__programme').order_by('section__batch__programme__name', 'section__name', 'roll_number', 'pk')
    if programme:
        students = students.filter(section__batch__programme_id=programme)
    if batch:
        students = students.filter(section__batch_id=batch)
    if section:
        students = students.filter(section_id=section)
    students = list(students)
    dues = dues_for_students([s.pk for s in students], day, head_id=head)
    rows = []
    for student in students:
        items = dues[student.pk]
        overdue = [d for d in items if d.instalment.due_date < day]
        row = {
            'student': student,
            'charged': sum(d.charged for d in items),
            'concession': sum(d.concession for d in items),
            'paid': sum(d.paid for d in items),
            'due': sum(d.principal_due for d in items) + (0 if head else sum(d.fine_due for d in items)),
            'overdue': sum(d.principal_due for d in overdue) + (0 if head else sum(d.fine_due for d in overdue)),
            'fine': 0 if head else sum(d.fine_due for d in items),
        }
        if overdue_only and row['overdue'] <= 0:
            continue
        rows.append(row)
    totals = {k: sum(r[k] for r in rows) for k in ('charged', 'concession', 'paid', 'due', 'overdue', 'fine')}
    return rows, totals


def day_collection(day):
    receipts = list(Receipt.objects.filter(paid_on=day).select_related('student__admin', 'received_by').order_by('number'))
    counting = [r for r in receipts if r.counts]
    by_mode, by_user = defaultdict(int), defaultdict(int)
    for r in counting:
        by_mode[r.get_mode_display()] += r.amount
        by_user[r.received_by.get_full_name() if r.received_by else '-'] += r.amount
    return {'receipts': receipts, 'total': sum(r.amount for r in counting), 'by_mode': dict(by_mode), 'by_user': dict(by_user),
            'cash': sum(r.amount for r in counting if r.mode == Receipt.CASH),
            'pending': sum(r.amount for r in counting if r.status == Receipt.PENDING)}


def structure_locked_instalments(structure):
    return charged_instalment_ids(structure)



# --- online payments (Razorpay) ---------------------------------------------------------------------------------------

def total_due(student, day=None):
    return sum(d.total_due for d in dues_for(student, day))


@transaction.atomic
def start_order(student, amount, user=None, link=None):
    """Create a Razorpay order for up to what is due today. Returns (OnlineOrder, Credentials)."""
    from . import razorpay
    from .models import OnlineOrder
    due = total_due(student)
    if amount <= 0 or amount < 100:
        raise FeeError('Pay at least Rs 1.')
    if amount > due:
        raise FeeError('That is more than what is due today (Rs %s).' % _r(due))
    creds = razorpay.credentials()
    order = razorpay.create_order(amount, 'student-%s' % student.pk, {'student_id': str(student.pk), 'roll': student.roll_number or ''})
    if order.get('amount') != amount or not order.get('id'):
        raise FeeError('Razorpay returned an unexpected order. Nothing was charged; please try again.')
    return OnlineOrder.objects.create(order_id=order['id'], student=student, amount=amount, link=link, started_by=user,
                                      mode=creds.mode), creds


@transaction.atomic
def credit_order(order_id, payment_id, amount, status='captured', source=''):
    """Credit a captured payment once. Returns the receipt, or None (unknown order, not captured, or amount mismatch).

    Safe to call any number of times and in any order (browser return, webhook, both): the order row is locked and a
    paid order is never credited again (check 11). A payment for more than is due now (paid at the counter meanwhile)
    is credited in full: what is due is allocated and the rest is shown on the receipt as excess, to be refunded.
    """
    from .models import OnlineOrder, PayLink
    order = OnlineOrder.objects.select_for_update().filter(order_id=order_id).first()
    if order is None:
        return None
    if order.status == OnlineOrder.PAID:
        return order.receipt
    if status != 'captured':
        return None
    if int(amount) != order.amount:
        order.status, order.payment_id = OnlineOrder.MISMATCH, payment_id
        order.note = 'Razorpay reported Rs %s for an order of Rs %s (%s). Not credited; check it in the Razorpay dashboard.' % (
            _r(int(amount)), _r(order.amount), source)
        order.save()
        return None
    student = Student.objects.select_for_update().get(pk=order.student_id)
    today = timezone.localdate()
    allocatable = min(order.amount, total_due(student, today))
    parts = allocate(dues_for(student, today), allocatable) if allocatable > 0 else []
    receipt = _issue_receipt(student, parts, order.amount, Receipt.ONLINE, payment_id, today, None, Receipt.CLEARED,
                             excess=order.amount - allocatable)
    order.status, order.payment_id, order.receipt = OnlineOrder.PAID, payment_id, receipt
    order.note = source
    order.save()
    if order.link_id:
        link = PayLink.objects.select_for_update().get(pk=order.link_id)
        if link.used_at is None:
            link.used_at = timezone.now()
            link.save()
    return receipt


@transaction.atomic
def fail_order(order_id, reason):
    from .models import OnlineOrder
    order = OnlineOrder.objects.select_for_update().filter(order_id=order_id).first()
    if order is not None and order.status == OnlineOrder.CREATED:
        order.status, order.note = OnlineOrder.FAILED, (reason or 'Payment failed')[:300]
        order.save()
    return order


@transaction.atomic
def record_refund(receipt, amount, user=None, refund_id=None, reference='', reason=''):
    """Record money given back. Idempotent for Razorpay refunds (same refund id). Returns the Refund.

    A refund first uses up the receipt's excess; anything beyond it puts that much back as due, undoing the receipt's
    allocation from the last part backwards (head payments first, the fine last).
    """
    from .models import Refund
    if refund_id:
        existing = Refund.objects.filter(refund_id=refund_id).first()
        if existing:
            return existing
    receipt = _locked(receipt)
    if receipt.status not in (Receipt.CLEARED, Receipt.PENDING):
        raise FeeError('This receipt is %s; there is nothing to refund.' % receipt.get_status_display().lower())
    refunded = sum(r.amount for r in receipt.refunds.all())
    if amount <= 0 or refunded + amount > receipt.amount:
        raise FeeError('At most Rs %s of this receipt can still be refunded.' % _r(receipt.amount - refunded))
    if not refund_id and not (reference or '').strip():
        raise FeeError('Enter the refund reference (cheque number, UTR, or Razorpay refund id).')
    excess_left = max(0, receipt.excess - refunded)
    beyond = max(0, amount - excess_left)
    if beyond:
        rows, now = [], timezone.now()
        given = sum(e.amount for e in receipt.entries.filter(kind=L.PAYMENT, note__startswith='Refund'))  # earlier refunds
        originals = receipt.entries.filter(kind=L.PAYMENT, reverses__isnull=True).exclude(note__startswith='Refund').order_by('-pk')
        for entry in originals:  # last allocated first
            available = -entry.amount
            skip = min(available, given)
            given, available = given - skip, available - skip
            if available <= 0:
                continue
            give_back = min(available, beyond)
            rows.append(L(student_id=entry.student_id, instalment_id=entry.instalment_id, head_id=entry.head_id, kind=L.PAYMENT,
                          amount=give_back, receipt=receipt, on_date=timezone.localdate(), created_by=user, created_at=now,
                          note='Refund %s' % (refund_id or reference)))
            beyond -= give_back
            if beyond <= 0:
                break
        bulk_create_audited(L, rows)
    return Refund.objects.create(receipt=receipt, amount=amount, refund_id=refund_id or None, reference=(reference or '').strip(),
                                 reason=(reason or '').strip(), recorded_by=user)


def make_link(student, user, days=7, amount=None):
    """A one-time parent payment link for `amount` (default: everything due today), never more than is due."""
    import secrets

    from .models import PayLink
    due = total_due(student)
    if due <= 0:
        raise FeeError('Nothing is due, so there is nothing to pay.')
    due = min(due, amount) if amount else due
    return PayLink.objects.create(token=secrets.token_urlsafe(32), student=student, amount=due, created_by=user,
                                  expires_at=timezone.now() + datetime.timedelta(days=days))


def reconcile(start_day, end_day):
    """Compare captured Razorpay payments with our online receipts for a date range (check 22)."""
    from . import razorpay
    start = int(datetime.datetime.combine(start_day, datetime.time.min, tzinfo=timezone.get_current_timezone()).timestamp())
    end = int(datetime.datetime.combine(end_day, datetime.time.max, tzinfo=timezone.get_current_timezone()).timestamp())
    theirs = {p['id']: p for p in razorpay.list_payments(start, end) if p.get('status') in ('captured', 'refunded')}
    ours = {r.reference: r for r in Receipt.objects.filter(mode=Receipt.ONLINE, paid_on__range=(start_day, end_day))
            .select_related('student__admin')}
    matched = [(ours[k], theirs[k]) for k in sorted(set(ours) & set(theirs))]
    amount_differs = [(r, p) for r, p in matched if p.get('amount') != r.amount]
    return {'matched': [m for m in matched if m not in amount_differs], 'amount_differs': amount_differs,
            'only_razorpay': [theirs[k] for k in sorted(set(theirs) - set(ours))],
            'only_ours': [ours[k] for k in sorted(set(ours) - set(theirs))]}


def summary_for_dashboard(term, day=None):
    """Fees tile: collected in the term, due today, students with overdue fees. Same numbers as the dues report."""
    day = day or timezone.localdate()
    rows, totals = dues_report(day=day)
    collected = 0
    if term is not None:
        collected = sum(r.amount - r.excess for r in Receipt.objects.filter(paid_on__range=(term.start_date, min(term.end_date, day)))
                        if r.counts)
    return {'collected': collected, 'due': totals['due'], 'overdue': totals['overdue'],
            'overdue_students': sum(1 for r in rows if r['overdue'] > 0), 'students': len(rows)}
