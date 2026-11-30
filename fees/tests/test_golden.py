"""Check 25 (and 9, 10, 16): the golden example in docs/FEES_ACCEPTANCE.md, figure by figure."""
from .base import RS, D, FeesWorld


class GoldenExampleTests(FeesWorld):
    def test_the_golden_example(self):
        from fees import services
        self.charge()
        self.give_concession(self.s1, kind='percent', percent=25, head=self.tuition)
        due = self.dues(self.s1, D(2026, 7, 1))
        self.assertEqual(due[1].total_due, 32000 * RS)  # 30,000 tuition + 2,000 exam
        self.assertEqual(due[2].total_due, 32000 * RS)

        r1 = self.pay(self.s1, 20000, 'cash', D(2026, 7, 10))
        self.assertEqual(self.payment_lines(r1), {(1, 'Tuition'): 20000})
        due = self.dues(self.s1, D(2026, 7, 10))
        self.assertEqual((due[1].heads[self.tuition]['due'], due[1].heads[self.exam]['due']), (10000 * RS, 2000 * RS))

        self.assertEqual(self.dues(self.s1, D(2026, 7, 20))[1].fine_due, 250 * RS)  # 5 days late
        r2 = self.pay(self.s1, 12300, 'cheque', D(2026, 7, 20), reference='CHQ 004512')
        self.assertEqual(self.payment_lines(r2), {(1, 'fine'): 250, (1, 'Tuition'): 10000, (1, 'Exam'): 2000, (2, 'Tuition'): 50})
        self.assertEqual(r2.status, 'pending')
        with self.tenant():
            self.assertEqual(services.pending_clearance(self.s1), 12300 * RS)
        self.assertEqual(self.dues(self.s1, D(2026, 7, 20))[1].total_due, 0)

        with self.tenant():
            services.mark_bounced(r2, self.accounts, 'insufficient funds')
        due = self.dues(self.s1, D(2026, 7, 23))
        self.assertEqual(due[1].principal_due, 12000 * RS)
        self.assertEqual(due[1].fine_due, 400 * RS)  # the fine runs again from 15 Jul: 8 days
        self.assertEqual(due[2].heads[self.tuition]['due'], 30000 * RS)

        r3 = self.pay(self.s1, 12400, 'upi', D(2026, 7, 25), reference='UPI 4411')
        self.assertEqual(self.payment_lines(r3), {(1, 'fine'): 500, (1, 'Tuition'): 10000, (1, 'Exam'): 1900})
        due = self.dues(self.s1, D(2026, 7, 25))
        self.assertEqual((due[1].heads[self.exam]['due'], due[1].fine_due, due[1].total_due), (100 * RS, 0, 100 * RS))

        with self.tenant():
            r1.refresh_from_db(), r2.refresh_from_db(), r3.refresh_from_db()
            self.assertEqual([r.number for r in (r1, r2, r3)], [1, 2, 3])
            self.assertEqual([r.status for r in (r1, r2, r3)], ['cleared', 'bounced', 'cleared'])
            self.assertEqual(r1.display_number, 'RCPT/2026-27/000001')
            # ledger balance: charges 84,000 - concessions 20,000 + fine 500 - payments 32,400 = 32,100 = 100 + 32,000
            self.assertEqual(services.balance(self.s1), 32100 * RS)
            self.assertEqual(services.pending_clearance(self.s1), 0)

    def test_the_other_student_is_untouched(self):
        self.charge()
        self.give_concession(self.s1, kind='percent', percent=25, head=self.tuition)
        self.pay(self.s1, 20000, 'cash', D(2026, 7, 10))
        self.assertEqual(self.dues(self.s2, D(2026, 7, 10))[1].total_due, 42000 * RS)
