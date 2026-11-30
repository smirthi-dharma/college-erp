"""Checks 6, 7, 9, 10, 16, 17, 19: charging, concessions, fines, allocation, receipts, corrections, and the ledger itself."""
import pathlib
import re

from django.db import IntegrityError, connection, transaction

from .base import RS, D, FeesWorld


class ChargingTests(FeesWorld):
    def test_charging_is_idempotent_and_optional_heads_go_only_to_assigned_students(self):
        from fees.models import LedgerEntry, OptionalHead
        with self.tenant():
            OptionalHead.objects.create(student=self.s2, head=self.bus)
        self.assertEqual(self.charge(), 2 * 2 + 2 * 3)  # stud1: tuition+exam x2; stud2: + bus x2
        self.assertEqual(self.charge(), 0)
        with self.tenant():
            self.assertFalse(LedgerEntry.objects.filter(student=self.s1, head=self.bus).exists())
            self.assertEqual(LedgerEntry.objects.filter(student=self.s2, head=self.bus).count(), 2)
            self.assertFalse(LedgerEntry.objects.filter(student=self.s3).exists())  # another batch

    def test_a_charged_instalment_is_locked_but_a_new_one_can_be_added(self):
        self.charge()
        client = self.as_user(self.accounts)
        response = client.get('/fees/instalments/%d/edit/' % self.inst1.pk, follow=True)
        self.assertContains(response, 'can no longer change')
        response = client.post('/fees/instalments/%d/edit/' % self.inst1.pk, {'name': 'x', 'due_date': '2026-07-15', 'head_%d' % self.tuition.pk: '1'})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            self.assertEqual(self.inst1.amounts.get(head=self.tuition).amount, 40000 * RS)
        response = client.post('/fees/structures/%d/instalments/add/' % self.structure.pk,
                               {'name': 'Instalment 3', 'due_date': '2027-02-15', 'head_%d' % self.exam.pk: '1500.50'})
        self.assertEqual(response.status_code, 302)
        with self.tenant():
            new = self.structure.instalments.get(number=3)
            self.assertEqual(new.amounts.get().amount, 150050)
        self.assertEqual(self.charge(), 2)  # only the new instalment, for both students

    def test_a_student_who_joins_later_is_charged_by_charging_again(self):
        self.charge()
        with self.tenant():
            self.s3.section_id = self.sec1
            self.s3.save()
        self.assertEqual(self.charge(), 4)


class ConcessionTests(FeesWorld):
    def test_requested_by_accounts_waits_for_the_college_admin(self):
        from fees import services
        self.charge()
        concession = self.give_concession(self.s1, approve=False, kind='amount', amount=5000 * RS, head=self.tuition, instalment=self.inst1)
        self.assertEqual(self.dues(self.s1, D(2026, 7, 1))[1].total_due, 42000 * RS)
        with self.tenant():
            services.decide_concession(concession, self.admin, approve=True)
        self.assertEqual(self.dues(self.s1, D(2026, 7, 1))[1].total_due, 37000 * RS)
        self.assertEqual(self.dues(self.s1, D(2026, 7, 1))[2].total_due, 42000 * RS)  # only instalment 1
        with self.tenant(), self.assertRaises(services.FeeError):
            services.decide_concession(concession, self.admin, approve=False)

    def test_a_rejected_concession_changes_nothing(self):
        from fees import services
        self.charge()
        concession = self.give_concession(self.s1, approve=False, kind='percent', percent=50)
        with self.tenant():
            services.decide_concession(concession, self.admin, approve=False)
        self.assertEqual(self.total_due(self.s1, D(2026, 7, 1)), 84000 * RS)

    def test_a_concession_never_exceeds_the_charge_and_rounds_to_the_paisa(self):
        self.charge()
        self.give_concession(self.s1, kind='amount', amount=99999 * RS, head=self.exam)
        self.give_concession(self.s2, kind='percent', percent='33.33', head=self.exam)
        due = self.dues(self.s1, D(2026, 7, 1))
        self.assertEqual(due[1].heads[self.exam]['due'], 0)
        self.assertEqual(self.dues(self.s2, D(2026, 7, 1))[1].heads[self.exam]['concession'], 66660)  # 33.33% of 2,000

    def test_an_approved_concession_reaches_charges_made_later(self):
        self.give_concession(self.s1, kind='percent', percent=10)
        self.charge()
        self.assertEqual(self.total_due(self.s1, D(2026, 7, 1)), 2 * 37800 * RS)


class FineAndAllocationTests(FeesWorld):
    def test_no_fine_before_or_on_the_due_date_and_the_cap_holds(self):
        self.charge()
        self.assertEqual(self.dues(self.s1, D(2026, 7, 15))[1].fine_due, 0)
        self.assertEqual(self.dues(self.s1, D(2026, 7, 16))[1].fine_due, 50 * RS)
        self.assertEqual(self.dues(self.s1, D(2026, 11, 1))[1].fine_due, 1000 * RS)

    def test_a_flat_fine(self):
        with self.tenant():
            self.structure.fine_kind, self.structure.fine_amount = 'flat', 300 * RS
            self.structure.save()
        self.charge()
        self.assertEqual(self.dues(self.s1, D(2026, 9, 1))[1].fine_due, 300 * RS)

    def test_paid_on_time_means_no_fine_later(self):
        self.charge()
        self.pay(self.s1, 42000, day=D(2026, 7, 14))
        self.assertEqual(self.dues(self.s1, D(2026, 9, 1))[1].total_due, 0)

    def test_a_part_payment_of_the_fine_freezes_only_what_is_paid(self):
        self.charge()
        receipt = self.pay(self.s1, 100, day=D(2026, 7, 20))  # fine is 250
        self.assertEqual(self.payment_lines(receipt), {(1, 'fine'): 100})
        self.assertEqual(self.dues(self.s1, D(2026, 7, 20))[1].fine_due, 150 * RS)
        receipt = self.pay(self.s1, 200, day=D(2026, 7, 20))
        self.assertEqual(self.payment_lines(receipt), {(1, 'fine'): 150, (1, 'Tuition'): 50})

    def test_overpaying_is_refused_and_nothing_is_written(self):
        from fees import services
        from fees.models import LedgerEntry, Receipt
        self.charge()
        with self.tenant(), self.assertRaises(services.FeeError):
            services.record_payment(self.s1, 84001 * RS, 'cash', D(2026, 7, 1), self.accounts)
        with self.tenant():
            self.assertFalse(Receipt.objects.exists())
            self.assertFalse(LedgerEntry.objects.filter(kind='payment').exists())

    def test_bad_payments_are_refused(self):
        from fees import services
        self.charge()
        with self.tenant():
            for args in ((0, 'cash', D(2026, 7, 1), ''), (100, 'cash', D(2099, 1, 1), ''), (100, 'cheque', D(2026, 7, 1), ''),
                         (100, 'crypto', D(2026, 7, 1), 'x')):
                with self.assertRaises(services.FeeError, msg=args):
                    services.record_payment(self.s1, args[0], args[1], args[2], self.accounts, args[3])

    def test_waiving_a_fine(self):
        from fees import services
        self.charge()
        with self.tenant():
            with self.assertRaises(services.FeeError):
                services.waive_fine(self.s1, self.inst1, 300 * RS, self.admin, 'too much', day=D(2026, 7, 20))
            with self.assertRaises(services.FeeError):
                services.waive_fine(self.s1, self.inst1, 100 * RS, self.admin, '', day=D(2026, 7, 20))
            services.waive_fine(self.s1, self.inst1, 200 * RS, self.admin, 'medical', day=D(2026, 7, 20))
            self.assertEqual(services.balance(self.s1), 84000 * RS)  # a waiver is not in the balance
        self.assertEqual(self.dues(self.s1, D(2026, 7, 20))[1].fine_due, 50 * RS)
        receipt = self.pay(self.s1, 50, day=D(2026, 7, 20))
        with self.tenant():
            self.assertEqual(services.waivers_for_receipt(receipt), 200 * RS)


class ReceiptTests(FeesWorld):
    def test_numbers_restart_each_financial_year_and_use_the_prefix(self):
        from fees.models import FeeSettings
        self.charge()
        with self.tenant():
            settings = FeeSettings.current()
            settings.receipt_prefix = 'GCE'
            settings.save()
        a = self.pay(self.s1, 10, day=D(2026, 3, 31))
        b = self.pay(self.s1, 10, day=D(2026, 3, 31))
        c = self.pay(self.s1, 10, day=D(2026, 4, 1))
        self.assertEqual([r.display_number for r in (a, b, c)], ['GCE/2025-26/000001', 'GCE/2025-26/000002', 'GCE/2026-27/000001'])

    def test_receipt_numbers_are_unique_in_the_database(self):
        from fees.models import Receipt
        self.charge()
        receipt = self.pay(self.s1, 10)
        with self.tenant(), self.assertRaises(IntegrityError), transaction.atomic():
            Receipt.objects.create(financial_year=receipt.financial_year, number=receipt.number, prefix='X', student=self.s1,
                                   mode='cash', amount=1, paid_on=receipt.paid_on, status='cleared')

    def test_the_counter_row_is_locked_while_numbering(self):
        source = pathlib.Path(__file__).resolve().parents[1].joinpath('services.py').read_text()
        self.assertIn('ReceiptCounter.objects.select_for_update()', source)

    def test_cancelling_reverses_the_money_and_keeps_the_number(self):
        from fees import services
        self.charge()
        receipt = self.pay(self.s1, 1000)
        with self.tenant():
            with self.assertRaises(services.FeeError):
                services.cancel_receipt(receipt, self.admin, '  ')
            services.cancel_receipt(receipt, self.admin, 'wrong student')
            receipt.refresh_from_db()
            self.assertEqual((receipt.status, receipt.number), ('cancelled', 1))
            self.assertEqual(services.balance(self.s1), 84000 * RS)
            with self.assertRaises(services.FeeError):
                services.cancel_receipt(receipt, self.admin, 'again')
        self.assertEqual(self.pay(self.s1, 10).number, 2)

    def test_only_a_cheque_or_dd_can_clear_or_bounce(self):
        from fees import services
        self.charge()
        cash = self.pay(self.s1, 10)
        dd = self.pay(self.s1, 10, 'dd', reference='DD 1')
        with self.tenant():
            for action in (lambda r: services.mark_cleared(r, self.accounts), lambda r: services.mark_bounced(r, self.accounts, 'x')):
                with self.assertRaises(services.FeeError):
                    action(cash)
            services.mark_cleared(dd, self.accounts)
            dd.refresh_from_db()
            self.assertEqual(dd.status, 'cleared')
            with self.assertRaises(services.FeeError):
                services.mark_bounced(dd, self.accounts, 'late')


class LedgerTests(FeesWorld):
    def test_ledger_rows_cannot_be_changed_or_deleted(self):
        from fees.models import LedgerEntry, LedgerImmutable
        self.charge()
        with self.tenant():
            entry = LedgerEntry.objects.first()
            entry.amount = 1
            for attempt in (entry.save, entry.delete, lambda: LedgerEntry.objects.all().update(amount=1),
                            lambda: LedgerEntry.objects.all().delete()):
                with self.assertRaises(LedgerImmutable):
                    attempt()

    def test_the_database_refuses_updates_and_deletes_too(self):
        self.charge()
        with self.tenant():
            for sql in ('UPDATE fees_ledgerentry SET amount = 1', 'DELETE FROM fees_ledgerentry'):
                with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql)

    def test_every_payment_is_in_the_audit_log(self):
        from audit_trail.models import AuditLog
        self.charge()
        receipt = self.pay(self.s1, 100)
        with self.tenant():
            self.assertTrue(AuditLog.objects.filter(model_label='fees.Receipt', object_pk=str(receipt.pk), action='create').exists())
            self.assertEqual(AuditLog.objects.filter(model_label='fees.LedgerEntry', action='create').count(), 4 + 4 + 1)

    def test_no_floats_in_fees_code(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        offenders = [str(p) for p in root.rglob('*.py') if 'tests' not in p.parts
                     and re.search(r'FloatField|float\(', p.read_text())]
        self.assertEqual(offenders, [])
