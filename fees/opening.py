"""Opening balances: dues carried over from the college's old system, imported from Excel (docs/FEES_ACCEPTANCE.md, D15).

One row per student per head: roll number (or e-mail), head, amount, optional note. Everything is checked first and the
file is applied all or nothing. Each import gets one "Opening balance" instalment per fee structure it touches, due on the
date chosen at upload, with or without the structure's late fine. Rolling back reverses the charges, and is refused once
any money, fine or waiver has touched them.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from audit_trail.bulk import bulk_create_audited
from bulk_import.parsing import clean_text
from main_app.models import Student

from .models import FeeHead, FeeStructure, Instalment, LedgerEntry, OpeningImport
from .services import to_paise

L = LedgerEntry
COLUMNS = ['roll_number', 'head', 'amount', 'note']
REQUIRED = {'head', 'amount'}


@dataclass
class Plan:
    rows: list = field(default_factory=list)  # (sheet row, student, head, paise, note)
    problems: list = field(default_factory=list)  # (sheet row, column, message)

    @property
    def ok(self):
        return not self.problems and bool(self.rows)

    @property
    def total(self):
        return sum(r[3] for r in self.rows)

    @property
    def students(self):
        return len({r[1].pk for r in self.rows})


def validate(headers, rows):
    plan = Plan()
    missing = REQUIRED - set(headers)
    if 'roll_number' not in headers and 'email' not in headers:
        missing.add('roll_number (or email)')
    if missing:
        plan.problems.append((1, ', '.join(sorted(missing)), 'missing column'))
        return plan
    heads = {h.name.strip().lower(): h for h in FeeHead.objects.all()}
    students = Student.objects.select_related('admin', 'section__batch')
    by_roll = {s.roll_number.strip().lower(): s for s in students if s.roll_number}
    by_email = {s.admin.email.lower(): s for s in students}
    structures = {s.batch_id: s for s in FeeStructure.objects.all()}
    already = set(L.objects.filter(kind=L.CHARGE, opening_import__status=OpeningImport.APPLIED, reverses__isnull=True)
                  .values_list('student_id', 'head_id'))
    seen = {}
    for number, values in rows:
        problems = []
        key = (values.get('roll_number') or '').strip().lower()
        student = by_roll.get(key) if key else by_email.get((values.get('email') or '').strip().lower())
        if student is None:
            problems.append(('roll_number', 'no student with this roll number or e-mail'))
        elif not student.admin.is_active:
            problems.append(('roll_number', 'this student is deactivated'))
        elif student.section_id is None or student.section.batch_id not in structures:
            problems.append(('roll_number', "this student's batch has no fee structure yet: create one first (it may have no instalments)"))
        head = heads.get((values.get('head') or '').strip().lower())
        if head is None:
            problems.append(('head', 'unknown fee head (create it under Fees > Heads first)'))
        paise, error = _amount(values.get('amount'))
        if error:
            problems.append(('amount', error))
        note, error = clean_text(values.get('note'), 300)
        if error:
            problems.append(('note', error))
        if student is not None and head is not None:
            if (student.pk, head.pk) in seen:
                problems.append(('head', 'same student and head as row %d' % seen[(student.pk, head.pk)]))
            elif (student.pk, head.pk) in already:
                problems.append(('head', 'this student already has an opening balance for this head (roll that import back first)'))
            seen.setdefault((student.pk, head.pk), number)
        if problems:
            plan.problems.extend((number, column, message) for column, message in problems)
        else:
            plan.rows.append((number, student, head, paise, note))
    return plan


def _amount(text):
    text = (text or '').replace(',', '').replace('Rs', '').replace('₹', '').strip()
    if not text:
        return None, 'is required'
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, 'is not a number'
    if value <= 0:
        return None, 'must be more than zero'
    if value != value.quantize(Decimal('0.01')):
        return None, 'has more than two decimals'
    if value > Decimal('10000000'):
        return None, 'is more than Rs 1 crore: check the figure'
    return to_paise(value), None


@transaction.atomic
def apply(plan, file_name, sha, due_date, charges_fine, user):
    batch = OpeningImport.objects.create(file_name=file_name[:255], file_sha256=sha, due_date=due_date, charges_fine=charges_fine,
                                         rows=len(plan.rows), total=plan.total, imported_by=user)
    instalments = {}
    now, today, entries = timezone.now(), timezone.localdate(), []
    for _number, student, head, paise, note in plan.rows:
        structure = FeeStructure.objects.get(batch_id=student.section.batch_id) if student.section.batch_id not in instalments else None
        if structure is not None:
            number = (structure.instalments.order_by('-number').values_list('number', flat=True).first() or 0) + 1
            instalments[student.section.batch_id] = Instalment.objects.create(
                structure=structure, number=number, name='Opening balance', due_date=due_date, is_opening=True,
                charges_fine=charges_fine)
        entries.append(L(student=student, instalment=instalments[student.section.batch_id], head=head, kind=L.CHARGE, amount=paise,
                         opening_import=batch, on_date=today, created_by=user, created_at=now,
                         note=('Opening balance: %s' % note if note else 'Opening balance')[:300]))
    bulk_create_audited(L, entries)
    return batch


def rollback_blockers(batch):
    instalments = Instalment.objects.filter(ledger__opening_import=batch).distinct()
    touched = (L.objects.filter(instalment__in=instalments).filter(Q(kind__in=(L.PAYMENT, L.FINE, L.WAIVER)) | Q(concession__isnull=False))
               .select_related('student__admin'))
    names = sorted({str(e.student) for e in touched})
    if not names:
        return []
    return ['money, a fine, a waiver or a concession already touches these dues: %s%s'
            % (', '.join(names[:5]), ' and %d more' % (len(names) - 5) if len(names) > 5 else '')]


@transaction.atomic
def rollback(batch, user):
    batch = OpeningImport.objects.select_for_update().get(pk=batch.pk)
    if batch.status != OpeningImport.APPLIED:
        return ['it was already rolled back']
    reasons = rollback_blockers(batch)
    if reasons:
        return reasons
    now, today = timezone.now(), timezone.localdate()
    rows = [L(student_id=e.student_id, instalment_id=e.instalment_id, head_id=e.head_id, kind=e.kind, amount=-e.amount,
              reverses=e, opening_import=batch, on_date=today, created_by=user, created_at=now, note='Opening balance import rolled back')
            for e in batch.entries.filter(reverses__isnull=True, reversed_by__isnull=True)]
    bulk_create_audited(L, rows)
    batch.status, batch.rolled_back_by, batch.rolled_back_at = OpeningImport.ROLLED_BACK, user, now
    batch.save()
    return []


def template_workbook():
    from openpyxl import Workbook

    from bulk_import.services import _to_bytes, safe_cell
    wb = Workbook()
    ws = wb.active
    ws.title = 'Opening balances'
    ws.append(COLUMNS)
    ws.append(['21CS001', 'Tuition', '12500', 'Balance from 2025-26'])
    notes = wb.create_sheet('Notes')
    for line in ('One row per student per fee head. Keep the header row; delete the example row.',
                 'roll_number: as in this ERP (or use an "email" column instead). Format it as Text so Excel keeps leading zeros.',
                 'amount: rupees, up to two decimals (12500 or 12500.50). note: optional.',
                 'Every student needs a fee structure for their batch (it may have no instalments).', '', 'Fee heads in this college:'):
        notes.append([line])
    for head in FeeHead.objects.all():
        notes.append([safe_cell(head.name)])
    return _to_bytes(wb)


def per_structure(plan):
    """[(structure name, students, total paise)] for the preview."""
    totals = defaultdict(lambda: [set(), 0])
    structures = {s.batch_id: s.name for s in FeeStructure.objects.all()}
    for _n, student, _head, paise, _note in plan.rows:
        entry = totals[structures[student.section.batch_id]]
        entry[0].add(student.pk)
        entry[1] += paise
    return [(name, len(ids), total) for name, (ids, total) in sorted(totals.items())]
