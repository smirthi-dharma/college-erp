"""Fees: heads, structures, instalments, concessions, receipts and the append-only ledger (pilot item 6, part 1).

Every amount is an integer number of paise. A student's balance is the sum of their ledger rows of the "balance" kinds; nothing
in the ledger is ever updated or deleted (model guard here, database trigger in migration 0002). A correction is a new row
that reverses an earlier one: same kind, same instalment and head, the amount negated, `reverses` pointing at the original.
"""
from django.db import models
from django.utils import timezone


class FeeSettings(models.Model):
    """One row per college: what goes on receipts."""
    receipt_prefix = models.CharField(max_length=20, default='RCPT')
    college_address = models.TextField(blank=True, default='')
    parent_links = models.BooleanField(default=True, help_text='Allow one-time payment links for parents (no login).')

    def __str__(self):
        return 'Fee settings'

    @classmethod
    def current(cls):
        return cls.objects.order_by('pk').first() or cls.objects.create()


class FeeHead(models.Model):
    """Tuition, Exam, Lab, Bus... `order` is the order money is applied within an instalment (after the fine)."""
    name = models.CharField(max_length=60, unique=True)
    order = models.PositiveSmallIntegerField(default=10)
    optional = models.BooleanField(default=False, help_text='Charged only to students it is assigned to (for example bus).')

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class FeeStructure(models.Model):
    """What one admission batch (a programme's intake year) pays, in instalments."""
    FINE_NONE, FINE_FLAT, FINE_PER_DAY = 'none', 'flat', 'per_day'
    FINE_KINDS = [(FINE_NONE, 'No late fine'), (FINE_FLAT, 'A flat amount once the due date has passed'),
                  (FINE_PER_DAY, 'An amount per day after the due date')]

    name = models.CharField(max_length=100)
    batch = models.OneToOneField('academics.Batch', on_delete=models.PROTECT, related_name='fee_structure')
    fine_kind = models.CharField(max_length=10, choices=FINE_KINDS, default=FINE_NONE)
    fine_amount = models.PositiveBigIntegerField(default=0)  # paise: the flat fine, or the fine per day
    fine_cap = models.PositiveBigIntegerField(default=0)  # paise: most fine per instalment for per-day fines; 0 = no cap

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def fine_on(self, due_date, day):
        """The late fine for an instalment due on `due_date` if still unpaid on `day` (paise)."""
        late_days = (day - due_date).days
        if late_days <= 0 or self.fine_kind == self.FINE_NONE:
            return 0
        if self.fine_kind == self.FINE_FLAT:
            return self.fine_amount
        fine = late_days * self.fine_amount
        return min(fine, self.fine_cap) if self.fine_cap else fine


class Instalment(models.Model):
    structure = models.ForeignKey(FeeStructure, on_delete=models.PROTECT, related_name='instalments')
    number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=60)
    due_date = models.DateField()
    is_opening = models.BooleanField(default=False)  # dues carried over from the old system (an OpeningImport), not the structure
    charges_fine = models.BooleanField(default=True)  # the structure's late fine applies to it

    class Meta:
        ordering = ['due_date', 'number']
        constraints = [models.UniqueConstraint(fields=['structure', 'number'], name='uniq_instalment_number')]

    def __str__(self):
        return '%s - %s' % (self.structure, self.name)


class InstalmentAmount(models.Model):
    instalment = models.ForeignKey(Instalment, on_delete=models.PROTECT, related_name='amounts')
    head = models.ForeignKey(FeeHead, on_delete=models.PROTECT)
    amount = models.PositiveBigIntegerField()  # paise

    class Meta:
        ordering = ['head__order', 'head__name']
        constraints = [models.UniqueConstraint(fields=['instalment', 'head'], name='uniq_instalment_head')]

    def __str__(self):
        return '%s: %s' % (self.instalment, self.head)


class OptionalHead(models.Model):
    """An optional head (bus, hostel...) assigned to one student."""
    student = models.ForeignKey('main_app.Student', on_delete=models.CASCADE, related_name='optional_heads')
    head = models.ForeignKey(FeeHead, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'head'], name='uniq_optional_head')]

    def __str__(self):
        return '%s for student #%s' % (self.head, self.student_id)


class Concession(models.Model):
    PERCENT, AMOUNT = 'percent', 'amount'
    KINDS = [(PERCENT, 'Percent off'), (AMOUNT, 'Fixed amount off (per instalment)')]
    REASONS = [('merit', 'Merit'), ('sibling', 'Sibling'), ('staff_ward', 'Staff ward'),
               ('government', 'Government scholarship'), ('management', 'Management quota'), ('other', 'Other')]
    REQUESTED, APPROVED, REJECTED = 'requested', 'approved', 'rejected'
    STATUSES = [(REQUESTED, 'Waiting for approval'), (APPROVED, 'Approved'), (REJECTED, 'Rejected')]

    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='concessions')
    head = models.ForeignKey(FeeHead, null=True, blank=True, on_delete=models.PROTECT, help_text='Empty: every head.')
    instalment = models.ForeignKey(Instalment, null=True, blank=True, on_delete=models.PROTECT, help_text='Empty: every instalment.')
    kind = models.CharField(max_length=10, choices=KINDS)
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    amount = models.PositiveBigIntegerField(null=True, blank=True)  # paise, per instalment and head
    reason = models.CharField(max_length=20, choices=REASONS)
    note = models.CharField(max_length=300, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default=REQUESTED)
    requested_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    decided_by = models.ForeignKey('main_app.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return 'Concession #%s' % self.pk

    def describe(self):
        what = ('%s%%' % self.percent.normalize()) if self.kind == self.PERCENT else 'Rs %s' % rupees(self.amount)
        return '%s off %s, %s' % (what, self.head or 'every head', self.instalment.name if self.instalment else 'every instalment')


class ReceiptCounter(models.Model):
    """The last receipt number used in a financial year. Locked (SELECT ... FOR UPDATE) while a receipt is numbered."""
    financial_year = models.CharField(max_length=7, unique=True)  # 2026-27
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return '%s: %s' % (self.financial_year, self.last)


class Receipt(models.Model):
    CASH, CHEQUE, DD, BANK, UPI, ONLINE = 'cash', 'cheque', 'dd', 'bank', 'upi', 'online'
    COUNTER_MODES = [(CASH, 'Cash'), (CHEQUE, 'Cheque'), (DD, 'Demand draft'), (BANK, 'Bank transfer / NEFT'),
                     (UPI, "UPI to the college's own QR")]
    MODES = COUNTER_MODES + [(ONLINE, 'Online (Razorpay)')]
    NEEDS_CLEARANCE = (CHEQUE, DD)
    NEEDS_REFERENCE = (CHEQUE, DD, BANK, UPI)
    CLEARED, PENDING, BOUNCED, CANCELLED = 'cleared', 'pending', 'bounced', 'cancelled'
    STATUSES = [(CLEARED, 'Received'), (PENDING, 'Pending clearance'), (BOUNCED, 'Bounced'), (CANCELLED, 'Cancelled')]

    financial_year = models.CharField(max_length=7)
    number = models.PositiveIntegerField()
    prefix = models.CharField(max_length=20)
    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='receipts')
    mode = models.CharField(max_length=10, choices=MODES)
    reference = models.CharField(max_length=100, blank=True, default='')  # cheque / DD / UTR / UPI reference
    amount = models.PositiveBigIntegerField()  # paise: all the money received
    excess = models.PositiveBigIntegerField(default=0)  # paise: received online beyond what was due; to be refunded
    paid_on = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES)
    status_note = models.CharField(max_length=300, blank=True, default='')
    received_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-financial_year', '-number']
        constraints = [models.UniqueConstraint(fields=['financial_year', 'number'], name='uniq_receipt_number')]

    def __str__(self):
        return self.display_number

    @property
    def display_number(self):
        return '%s/%s/%06d' % (self.prefix, self.financial_year, self.number)

    @property
    def counts(self):
        """Money that is (or may still become) the college's: not bounced and not cancelled."""
        return self.status in (self.CLEARED, self.PENDING)


class OpeningImport(models.Model):
    """One Excel file of dues carried over from the college's old system (D15). Rolled back by reversing rows."""
    APPLIED, ROLLED_BACK = 'applied', 'rolled_back'
    STATUSES = [(APPLIED, 'Applied'), (ROLLED_BACK, 'Rolled back')]

    file_name = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64)
    due_date = models.DateField()
    charges_fine = models.BooleanField(default=False)
    rows = models.PositiveIntegerField(default=0)
    total = models.PositiveBigIntegerField(default=0)  # paise
    status = models.CharField(max_length=12, choices=STATUSES, default=APPLIED)
    imported_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    rolled_back_by = models.ForeignKey('main_app.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    rolled_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return 'Opening balances #%s' % self.pk


class LedgerImmutable(Exception):
    pass


class LedgerQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise LedgerImmutable('Ledger entries cannot be changed; add a reversing entry instead.')

    def delete(self):
        raise LedgerImmutable('Ledger entries cannot be deleted; add a reversing entry instead.')


class LedgerEntry(models.Model):
    CHARGE, CONCESSION, FINE, PAYMENT, WAIVER = 'charge', 'concession', 'fine', 'payment', 'waiver'
    KINDS = [(CHARGE, 'Charge'), (CONCESSION, 'Concession'), (FINE, 'Late fine'), (PAYMENT, 'Payment'), (WAIVER, 'Fine waived')]
    BALANCE_KINDS = (CHARGE, CONCESSION, FINE, PAYMENT)  # a waiver cancels a fine that was never charged: not in the balance

    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='ledger')
    instalment = models.ForeignKey(Instalment, on_delete=models.PROTECT, related_name='ledger')
    head = models.ForeignKey(FeeHead, null=True, blank=True, on_delete=models.PROTECT)  # empty for fines and fine payments
    kind = models.CharField(max_length=12, choices=KINDS)
    amount = models.BigIntegerField()  # paise; charges and fines positive, concessions and payments negative
    receipt = models.ForeignKey(Receipt, null=True, blank=True, on_delete=models.PROTECT, related_name='entries')
    concession = models.ForeignKey(Concession, null=True, blank=True, on_delete=models.PROTECT, related_name='entries')
    reverses = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversed_by')
    opening_import = models.ForeignKey(OpeningImport, null=True, blank=True, on_delete=models.PROTECT, related_name='entries')
    on_date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=300, blank=True, default='')
    created_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    objects = LedgerQuerySet.as_manager()

    class Meta:
        ordering = ['created_at', 'pk']
        indexes = [models.Index(fields=['student', 'instalment'])]

    def __str__(self):
        return 'Ledger #%s %s %s' % (self.pk, self.kind, self.amount)

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise LedgerImmutable('Ledger entries cannot be changed; add a reversing entry instead.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise LedgerImmutable('Ledger entries cannot be deleted; add a reversing entry instead.')


class PayLink(models.Model):
    """A one-time link a parent can pay through without logging in (D10). Shows only name, roll number and amount."""
    token = models.CharField(max_length=64, unique=True)
    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='pay_links')
    amount = models.PositiveBigIntegerField()  # paise, the amount due when the link was made
    created_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return 'Payment link #%s' % self.pk

    @property
    def usable(self):
        return self.used_at is None and self.expires_at > timezone.now()


class OnlineOrder(models.Model):
    """One Razorpay order. Credited once, whichever of the browser return and the webhook arrives first."""
    CREATED, PAID, FAILED, MISMATCH = 'created', 'paid', 'failed', 'mismatch'
    STATUSES = [(CREATED, 'Started'), (PAID, 'Paid'), (FAILED, 'Failed'), (MISMATCH, 'Amount mismatch: check')]

    order_id = models.CharField(max_length=40, unique=True)
    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='online_orders')
    amount = models.PositiveBigIntegerField()  # paise
    link = models.ForeignKey(PayLink, null=True, blank=True, on_delete=models.PROTECT, related_name='orders')
    started_by = models.ForeignKey('main_app.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    mode = models.CharField(max_length=4)  # test / live, from the key used
    status = models.CharField(max_length=10, choices=STATUSES, default=CREATED)
    payment_id = models.CharField(max_length=40, blank=True, default='')
    receipt = models.OneToOneField(Receipt, null=True, blank=True, on_delete=models.PROTECT, related_name='online_order')
    note = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return 'Online order %s' % self.order_id


class Refund(models.Model):
    """Money given back. Online refunds are made by the college in its Razorpay dashboard and arrive by webhook (D13)."""
    receipt = models.ForeignKey(Receipt, on_delete=models.PROTECT, related_name='refunds')
    amount = models.PositiveBigIntegerField()  # paise
    refund_id = models.CharField(max_length=40, null=True, blank=True, unique=True)  # Razorpay's id, for online refunds
    reference = models.CharField(max_length=100, blank=True, default='')
    reason = models.CharField(max_length=300, blank=True, default='')
    recorded_by = models.ForeignKey('main_app.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return 'Refund #%s' % self.pk


def rupees(paise):
    """12345 -> '123.45'; whole rupees without decimals: 4000000 -> '40,000'. Indian digit grouping."""
    paise = int(paise or 0)
    sign, paise = ('-' if paise < 0 else ''), abs(paise)
    whole, frac = divmod(paise, 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ','.join(groups + [tail])
    return '%s%s%s' % (sign, digits, '.%02d' % frac if frac else '')
