"""The NAAC data pack as one Excel file (N13): Read me, Summary, then supporting rows per metric."""
import io

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from bulk_import.services import safe_cell

from . import frameworks, services

BOLD = Font(bold=True)


def _cell(value):
    return safe_cell(value) if isinstance(value, str) else value


def _sheet(book, title, header, rows):
    sheet = book.create_sheet(title[:31])
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = BOLD
    for row in rows:
        sheet.append([_cell(v) for v in row])
    if not rows:
        sheet.append(['Nothing for this year.'])
    return sheet


def build(year, college_name, framework=frameworks.CURRENT):
    facts = services.facts(year)
    book = Workbook()
    readme = book.active
    readme.title = 'Read me'
    for line in (
        ['NAAC data pack', safe_cell(college_name)],
        ['Academic year', '%s (1 Jul %d to 30 Jun %d)' % (year.label, year.first, year.first + 1)],
        ['Format', framework.name],
        ['Made', timezone.localtime().strftime('%d %b %Y %H:%M')],
        [],
        ['Check every figure against NAAC\'s current manual before filing. NAAC announced Binary Accreditation and'],
        ['Maturity-Based Graded Levels in 2025; this pack follows the AQAR format named above.'],
        ['"ERP" figures are counted from this college\'s records; "Typed by the college" figures were entered by the college admin.'],
        ['Full-time teachers are the active teacher logins: the ERP does not record part-time or guest status.'],
    ):
        readme.append(line)
    readme['A1'].font = BOLD
    readme.column_dimensions['A'].width = 18
    readme.column_dimensions['B'].width = 80

    summary = book.create_sheet('Summary')
    summary.append(['Metric', 'What', 'Value', 'Source', 'How it was counted', 'Still needed'])
    for cell in summary[1]:
        cell.font = BOLD
    for metric, value in frameworks.summary(facts, framework):
        summary.append([metric.code, metric.title, safe_cell(value.text), metric.source, metric.how, value.missing])
    for column, width in zip('ABCDEF', (9, 48, 48, 26, 70, 50), strict=True):
        summary.column_dimensions[column].width = width
    for row in summary.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical='top')

    _sheet(book, 'EP 1.1 and 1.2.1 Programmes', ['Code', 'Programme', 'Department', 'Elective course system'], services.programme_rows(year))
    _sheet(book, 'EP 1.2 and 2.6.1 Courses', ['Programme', 'Semester', 'Code', 'Course', 'Kind', 'COs stated'], services.course_rows(year))
    _sheet(book, 'EP 2.1 Students', ['Roll number', 'Name', 'Programme', 'Batch', 'Section', 'Admitted this year (2.1.1)', 'Outgoing (EP 2.2)'],
           services.student_rows(year))
    _sheet(book, 'EP 3.1 Teachers', ['Employee ID', 'Name', 'Department'], services.teacher_rows())
    _sheet(book, '5.1 Scholarships', ['Group', 'Roll number', 'Name', 'Reason', 'Amount in the year (Rs)'], services.scholarship_rows(year))

    outcome_codes, rows = services.attainment_rows(year)
    _sheet(book, '2.6.2 Course attainment', ['Term', 'Code', 'Course', 'Class', 'Students', 'CO levels'] + outcome_codes,
           [list(row[:6]) + [float(row[6][c]) if row[6].get(c) is not None else None for c in outcome_codes] for row in rows])
    batch_rows = []
    for batch, values in services.batch_attainment_rows(year):
        batch_rows.append([str(batch)] + ['%s: %s' % (code, value if value is not None else '-') for code, value in values])
    _sheet(book, '2.6.2 Programme attainment', ['Outgoing batch', 'PO / PSO attainment (direct, average of the courses)'], batch_rows)

    areas, answer = facts['egovernance']
    _sheet(book, '6.2.3 E-governance', ['Area', 'Records in the ERP this year'], [(name, 'Yes' if on else 'No') for name, on in areas.items()] + [('Answer', answer)])

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
