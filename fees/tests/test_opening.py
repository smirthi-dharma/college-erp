"""Check 8 (D15): opening balances from Excel. Preview, all or nothing, rollback while untouched, admin only."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from .base import RS, D, FeesWorld


def xlsx(rows, headers=('roll_number', 'head', 'amount', 'note'), name='opening.xlsx'):
    book = Workbook()
    sheet = book.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    book.save(buffer)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


class OpeningWorld(FeesWorld):
    def setUp(self):
        super().setUp()
        with self.tenant():
            for user, roll in ((self.stud1, '21CS001'), (self.stud2, '21CS002'), (self.stud3, '21EC001')):
                user.student.roll_number = roll
                user.student.save()
        self.client_admin = self.as_user(self.admin)

    def upload(self, rows, due='2026-06-30', fine=False, **kwargs):
        data = {'file': xlsx(rows, **kwargs), 'due_date': due}
        if fine:
            data['charges_fine'] = 'on'
        return self.client_admin.post('/fees/opening/', data)

    def confirm(self, response):
        return self.client_admin.post('/fees/opening/confirm/', {'token': response.context['token']}, follow=True)

    def opening_due(self, student, day=None):
        day = day or D(2026, 7, 1)
        return sum(d.total_due for d in self.dues(student, day).values() if d.instalment.is_opening)


class ImportTests(OpeningWorld):
    def test_preview_then_import_then_the_dues_include_them_without_a_fine(self):
        response = self.upload([('21CS001', 'Tuition', '12500', 'Balance 2025-26'), ('21cs002', 'exam', '1,000.50', '')])
        self.assertContains(response, '2 balance(s) for 2 student(s), Rs 13,500.50 in all.')
        from fees.models import LedgerEntry
        with self.tenant():
            self.assertFalse(LedgerEntry.objects.filter(opening_import__isnull=False).exists())  # a preview writes nothing
        self.assertContains(self.confirm(response), 'Imported 2 opening balance(s) for 2 student(s).')
        self.assertEqual(self.opening_due(self.s1), 12500 * RS)
        self.assertEqual(self.opening_due(self.s2, D(2026, 12, 31)), 100050)  # late, but no fine was asked for
        self.assertEqual(self.client_admin.post('/fees/opening/confirm/', {'token': response.context['token']}).status_code, 302)
        from fees.models import OpeningImport
        with self.tenant():
            self.assertEqual(OpeningImport.objects.count(), 1)  # the same preview cannot be imported twice

    def test_with_the_fine_and_paid_first_as_the_oldest_due(self):
        self.confirm(self.upload([('21CS001', 'Tuition', '5000', '')], due='2026-06-30', fine=True))
        self.assertEqual(self.dues(self.s1, D(2026, 7, 5))[self.opening_number()].fine_due, 250 * RS)  # 5 days x Rs 50
        receipt = self.pay(self.s1, 5250, day=D(2026, 7, 5))
        self.assertEqual(self.payment_lines(receipt), {(self.opening_number(), 'fine'): 250, (self.opening_number(), 'Tuition'): 5000})

    def opening_number(self):
        from fees.models import Instalment
        with self.tenant():
            return Instalment.objects.get(is_opening=True).number

    def test_one_bad_row_means_nothing_is_imported_and_every_problem_is_listed(self):
        from fees.models import FeeStructure, LedgerEntry, OpeningImport
        with self.tenant():
            FeeStructure.objects.create(name='C2', batch_id=self.batch2)
            self.s3.admin.is_active = False
            self.s3.admin.save()
        response = self.upload([('21CS001', 'Tuition', '100', ''), ('NOPE', 'Tuition', '100', ''), ('21CS002', 'Hostel', '100', ''),
                                ('21CS002', 'Exam', 'abc', ''), ('21CS002', 'Tuition', '0', ''), ('21CS002', 'Tuition', '1.234', ''),
                                ('21CS001', 'tuition', '50', ''), ('21EC001', 'Tuition', '10', '')])
        problems = {(row, column) for row, column, _ in response.context['problems']}
        self.assertEqual(problems, {(3, 'roll_number'), (4, 'head'), (5, 'amount'), (6, 'amount'), (7, 'amount'),
                                    (7, 'head'), (8, 'head'), (9, 'roll_number')})  # rows 6/7 and 2/8: same student and head
        self.assertNotContains(response, 'Import these balances')
        self.assertEqual(self.client_admin.get('/fees/opening/problems.xlsx').status_code, 200)
        self.assertEqual(self.client_admin.post('/fees/opening/confirm/', {'token': response.context['token']}).status_code, 302)
        with self.tenant():
            self.assertFalse(OpeningImport.objects.exists())
            self.assertFalse(LedgerEntry.objects.filter(opening_import__isnull=False).exists())

    def test_a_student_whose_batch_has_no_structure_and_a_second_import_of_the_same_head_are_refused(self):
        response = self.upload([('21EC001', 'Tuition', '100', '')])
        self.assertContains(response, 'has no fee structure yet')
        self.confirm(self.upload([('21CS001', 'Tuition', '100', '')]))
        self.assertContains(self.upload([('21CS001', 'Tuition', '100', '')]), 'already has an opening balance for this head')
        self.assertContains(self.upload([('21CS001', 'Exam', '100', '')], name='other.xlsx'), '1 balance(s)')

    def test_missing_columns_and_unsafe_files(self):
        self.assertContains(self.upload([('21CS001', '100')], headers=('roll_number', 'amount')), 'missing column')
        response = self.client_admin.post('/fees/opening/', {'file': SimpleUploadedFile('x.xls', b'not excel'), 'due_date': '2026-06-30'})
        self.assertContains(response, 'Only .xlsx files', status_code=400)


class SafetyTests(OpeningWorld):
    def test_roll_back_while_untouched_but_not_after_money_arrives(self):
        from fees.models import OpeningImport
        self.confirm(self.upload([('21CS001', 'Tuition', '5000', ''), ('21CS002', 'Tuition', '7000', '')]))
        with self.tenant():
            first = OpeningImport.objects.get()
        self.pay(self.s1, 100, day=D(2026, 7, 1))
        response = self.client_admin.post('/fees/opening/%d/rollback/' % first.pk, follow=True)
        self.assertContains(response, 'Cannot roll back')
        self.assertEqual(self.opening_due(self.s2), 7000 * RS)
        from fees import services
        with self.tenant():
            services.cancel_receipt(self.receipts_of(self.s1)[0], self.admin, 'wrong')
        self.assertContains(self.client_admin.post('/fees/opening/%d/rollback/' % first.pk, follow=True), 'Cannot roll back')  # still touched
        self.confirm(self.upload([('21CS002', 'Exam', '300', '')], name='second.xlsx'))
        with self.tenant():
            second = OpeningImport.objects.latest('pk')
        self.assertContains(self.client_admin.post('/fees/opening/%d/rollback/' % second.pk, follow=True), 'Rolled back')
        with self.tenant():
            second.refresh_from_db()
            self.assertEqual(second.status, 'rolled_back')
        self.assertEqual(self.opening_due(self.s2), 7000 * RS)  # the first import's Rs 7,000 stays, the Rs 300 is gone

    def receipts_of(self, student):
        from fees.models import Receipt
        with self.tenant():
            return list(Receipt.objects.filter(student=student))

    def test_concessions_and_charging_never_touch_opening_balances_and_they_cannot_be_edited(self):
        from fees.models import Instalment
        self.charge()
        self.confirm(self.upload([('21CS001', 'Tuition', '5000', '')]))
        self.give_concession(self.s1, kind='percent', percent=50)
        self.assertEqual(self.charge(), 0)  # nothing new: the opening instalment is never charged from the structure
        self.assertEqual(self.opening_due(self.s1), 5000 * RS)
        with self.tenant():
            opening = Instalment.objects.get(is_opening=True)
        response = self.as_user(self.accounts).post('/fees/instalments/%d/edit/' % opening.pk,
                                                    {'name': 'x', 'due_date': '2026-06-30', 'head_%d' % self.tuition.pk: '1'}, follow=True)
        self.assertContains(response, 'comes from an import')
        with self.tenant():
            self.assertFalse(opening.amounts.exists())

    def test_only_the_college_admin(self):
        for user in (self.accounts, self.principal, self.staff1, self.stud1):
            client = self.as_user(user)
            for path in ('/fees/opening/', '/fees/opening/template.xlsx', '/fees/opening/problems.xlsx'):
                self.assertEqual(client.get(path).status_code, 403, (user.email, path))
            self.assertEqual(client.post('/fees/opening/confirm/', {'token': 'x'}).status_code, 403)
            self.assertEqual(client.post('/fees/opening/1/rollback/').status_code, 403)
        self.assertEqual(self.client_admin.get('/fees/opening/template.xlsx').status_code, 200)
