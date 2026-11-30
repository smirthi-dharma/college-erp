"""A college with a fee structure, shared by the fees tests (docs/FEES_ACCEPTANCE.md, golden example).

On top of the access-control world (main_app/tests/world.py: stud1 and stud2 in section sec1 of batch1, stud3 in batch2):
heads Tuition (order 1), Exam (order 2), Bus (optional, order 3); structure "C1 2025" for batch1 with a fine of Rs 50 per day,
at most Rs 1,000 per instalment; instalment 1 due 15 Jul 2026 and instalment 2 due 15 Dec 2026, each Tuition Rs 40,000 +
Exam Rs 2,000 (+ Bus Rs 5,000 for students it is assigned to). `accounts` is an Accounts user, `principal` Management.
"""
import datetime

from django_tenants.utils import tenant_context

from main_app.tests.world import WorldTestCase

D = datetime.date
RS = 100  # paise per rupee


class FeesWorld(WorldTestCase):
    def setUp(self):
        super().setUp()
        from fees.models import FeeHead, FeeStructure, Instalment, InstalmentAmount
        self.accounts = self.make_user(self.college_a, 'accounts@a.in', '6', 'Anu', 'Accounts')
        self.principal = self.make_user(self.college_a, 'principal@a.in', '5', 'Prin', 'Cipal')
        with tenant_context(self.college_a):
            self.tuition = FeeHead.objects.create(name='Tuition', order=1)
            self.exam = FeeHead.objects.create(name='Exam', order=2)
            self.bus = FeeHead.objects.create(name='Bus', order=3, optional=True)
            self.structure = FeeStructure.objects.create(name='C1 2025', batch_id=self.batch1, fine_kind='per_day',
                                                         fine_amount=50 * RS, fine_cap=1000 * RS)
            self.inst1 = Instalment.objects.create(structure=self.structure, number=1, name='Instalment 1', due_date=D(2026, 7, 15))
            self.inst2 = Instalment.objects.create(structure=self.structure, number=2, name='Instalment 2', due_date=D(2026, 12, 15))
            for inst in (self.inst1, self.inst2):
                InstalmentAmount.objects.create(instalment=inst, head=self.tuition, amount=40000 * RS)
                InstalmentAmount.objects.create(instalment=inst, head=self.exam, amount=2000 * RS)
                InstalmentAmount.objects.create(instalment=inst, head=self.bus, amount=5000 * RS)
            self.s1, self.s2, self.s3 = (u.student for u in (self.stud1, self.stud2, self.stud3))

    # -- helpers ---------------------------------------------------------------------------------------------------
    def tenant(self):
        return tenant_context(self.college_a)

    def charge(self):
        from fees import services
        with self.tenant():
            return services.apply_structure(self.structure, self.accounts)

    def give_concession(self, student, approve=True, **fields):
        from fees import services
        fields.setdefault('reason', 'merit')
        with self.tenant():
            return services.request_concession(student, self.admin if approve else self.accounts, approve=approve, **fields)

    def pay(self, student, rupees, mode='cash', day=None, reference='', by=None):
        from fees import services
        if mode != 'cash' and not reference:
            reference = 'REF-%s' % rupees
        with self.tenant():
            return services.record_payment(student, int(rupees * RS), mode, day or D(2026, 7, 1), by or self.accounts, reference)

    def dues(self, student, day):
        from fees import services
        with self.tenant():
            return {d.instalment.number: d for d in services.dues_for(student, day)}

    def total_due(self, student, day):
        return sum(d.total_due for d in self.dues(student, day).values())

    def payment_lines(self, receipt):
        """{(instalment number, head name or 'fine'): rupees} of a receipt's payment rows (reversals excluded)."""
        with self.tenant():
            return {(e.instalment.number, e.head.name if e.head else 'fine'): -e.amount / RS
                    for e in receipt.entries.filter(kind='payment', reverses__isnull=True).select_related('instalment', 'head')}
