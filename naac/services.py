"""Counting for the NAAC data pack (docs/NAAC_ACCEPTANCE.md). Read-only: nothing here writes, except `save_figures`.

`facts(year)` does a fixed number of queries whatever the size of the college; the supporting rows for the Excel file
are separate functions, used only by the download.
"""
import datetime
import math
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Count, Max, Min

from academics.models import AcademicTerm, Batch, Enrolment, Programme, Subject, SubjectOffering

from .models import YearFigure


@dataclass(frozen=True)
class Year:
    first: int  # 2025 for 2025-26

    @property
    def start(self):
        return datetime.date(self.first, 7, 1)

    @property
    def end(self):
        return datetime.date(self.first + 1, 6, 30)

    @property
    def label(self):
        return '%d-%02d' % (self.first, (self.first + 1) % 100)

    def __str__(self):
        return self.label


def year_of(day):
    return Year(day.year if day.month >= 7 else day.year - 1)


def years(today):
    """Every academic year that a term touches, newest first; the current year when there are no terms yet (N1)."""
    span = AcademicTerm.objects.aggregate(first=Min('start_date'), last=Max('end_date'))
    if span['first'] is None:
        return [year_of(today)]
    newest, oldest = year_of(span['last']).first, year_of(span['first']).first
    return [Year(first) for first in range(newest, oldest - 1, -1)]


def percent(part, whole):
    if part is None or not whole:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def offerings(year):
    """Classes of every term that overlaps the year (a term belongs to every year it touches)."""
    return SubjectOffering.objects.filter(term__start_date__lte=year.end, term__end_date__gte=year.start)


def _in_year(year):
    return {'on_date__gte': year.start, 'on_date__lte': year.end}


def enrolled_students(year):
    """Students enrolled in a class of the year, unless withdrawn before it began (N4)."""
    return (Enrolment.objects.filter(offering__in=offerings(year))
            .exclude(status=Enrolment.WITHDRAWN, withdrawn_on__lt=year.start)
            .values('student_id').distinct())


def outgoing_batches(year):
    """Batches whose programme ends in this year (N6): start year + years of the programme - 1 = the year's first year."""
    return [b for b in Batch.objects.select_related('programme').order_by('programme__code', 'start_year')
            if b.start_year + math.ceil(b.programme.duration_semesters / 2) - 1 == year.first]


def teachers():
    """Every active teacher login (N3: the ERP holds no part-time or guest status)."""
    from main_app.models import CustomUser, Staff
    return Staff.objects.filter(admin__is_active=True, admin__user_type=CustomUser.STAFF)


def figures(year):
    return {f.code: f for f in YearFigure.objects.filter(year=year.first)}


@transaction.atomic
def save_figures(year, values, user):
    """values: {code: (number or None, note)}. None removes the figure ("not entered"). Saves one by one, so each is audited."""
    existing = figures(year)
    changed = 0
    for code, (number, note) in values.items():
        current = existing.get(code)
        if number is None:
            if current is not None:
                current.delete()
                changed += 1
            continue
        if current is None:
            YearFigure.objects.create(year=year.first, code=code, value=number, note=note, updated_by=user)
            changed += 1
        elif (current.value, current.note) != (number, note):
            current.value, current.note, current.updated_by = number, note, user
            current.save()
            changed += 1
    return changed


def _scholarship_entries(year):
    """Concession ledger entries of the year and their reversals (N9). Only an approved concession ever gets entries."""
    from fees.models import LedgerEntry
    return (LedgerEntry.objects.filter(kind=LedgerEntry.CONCESSION, **_in_year(year))
            .select_related('concession', 'reverses__concession'))


def scholarships(year):
    """{'government': (students, paise), 'college': (students, paise)} with reversals netted out per student."""
    net = defaultdict(int)
    for entry in _scholarship_entries(year):
        concession = entry.concession or entry.reverses.concession
        group = 'government' if concession.reason == 'government' else 'college'
        net[(group, entry.student_id)] += -entry.amount
    result = {'government': [0, 0], 'college': [0, 0]}
    for (group, _student), paise in net.items():
        if paise > 0:
            result[group][0] += 1
            result[group][1] += paise
    return {k: tuple(v) for k, v in result.items()}


def egovernance(year):
    """Which of NAAC's four areas the ERP holds records of in this year (N12)."""
    from fees.models import Receipt
    from main_app.models import Attendance, CustomUser
    from messaging.models import DigestMessage
    from obe.models import Assessment
    areas = {
        'Administration': Attendance.objects.filter(date__gte=year.start, date__lte=year.end).exists(),
        'Finance and accounts': Receipt.objects.filter(paid_on__gte=year.start, paid_on__lte=year.end).exists(),
        'Student admission and support': (
            CustomUser.objects.filter(user_type=CustomUser.STUDENT, created_at__date__gte=year.start, created_at__date__lte=year.end).exists()
            or DigestMessage.objects.filter(status__in=DigestMessage.ACCEPTED, digest_date__gte=year.start, digest_date__lte=year.end).exists()),
        'Examination': Assessment.objects.filter(status=Assessment.LOCKED, locked_at__date__gte=year.start, locked_at__date__lte=year.end).exists(),
    }
    used = sum(areas.values())
    answer = {4: 'A. All 4', 3: 'B. Any 3', 2: 'C. Any 2', 1: 'D. Any 1', 0: 'E. None'}[used]
    return areas, answer


def facts(year):
    """Every number the Summary shows, in a fixed number of queries."""
    offs = offerings(year)
    from main_app.models import Student
    courses = list(Subject.objects.filter(subjectoffering__in=offs).distinct()
                   .annotate(cos=Count('course_outcomes', distinct=True)).values_list('pk', 'cos'))
    outgoing = outgoing_batches(year)
    return {
        'year': year,
        'programmes': Programme.objects.filter(subject__subjectoffering__in=offs).distinct().count(),
        'elective_programmes': Programme.objects.filter(subject__subjectoffering__in=offs.filter(kind=SubjectOffering.ELECTIVE)).distinct().count(),
        'courses': len(courses),
        'courses_with_cos': sum(1 for _pk, cos in courses if cos),
        'classes': offs.count(),
        'students': enrolled_students(year).count(),
        'admitted': Student.objects.filter(section__batch__start_year=year.first).count(),
        'outgoing': Student.objects.filter(section__batch__in=outgoing).count(),
        'outgoing_batches': len(outgoing),
        'teachers': teachers().count(),
        'figures': {code: f.value for code, f in figures(year).items()},
        'scholarships': scholarships(year),
        'egovernance': egovernance(year),
    }


# --- supporting rows for the Excel file (download only) ---------------------------------------------------------------

def programme_rows(year):
    offs = offerings(year)
    elective = set(Programme.objects.filter(subject__subjectoffering__in=offs.filter(kind=SubjectOffering.ELECTIVE)).values_list('pk', flat=True))
    return [(p.code, p.name, p.department.name, 'Yes' if p.pk in elective else 'No')
            for p in Programme.objects.filter(subject__subjectoffering__in=offs).distinct().select_related('department').order_by('code')]


def course_rows(year):
    subjects = (Subject.objects.filter(subjectoffering__in=offerings(year)).distinct().select_related('programme')
                .annotate(cos=Count('course_outcomes', distinct=True)).order_by('programme__code', 'semester', 'code'))
    return [(s.programme.code, s.semester, s.code, s.name, s.get_kind_display(), s.cos) for s in subjects]


def student_rows(year):
    from main_app.models import Student
    ids = enrolled_students(year).values_list('student_id', flat=True)
    admitted = {b.pk for b in Batch.objects.filter(start_year=year.first)}
    outgoing = {b.pk for b in outgoing_batches(year)}
    rows = []
    for s in (Student.objects.filter(pk__in=ids).select_related('admin', 'section__batch__programme')
              .order_by('section__batch__programme__code', 'roll_number', 'admin__last_name')):
        batch = s.section.batch if s.section_id else None
        rows.append((s.roll_number or '', '%s %s' % (s.admin.first_name, s.admin.last_name), batch.programme.code if batch else '',
                     batch.start_year if batch else '', str(s.section.name) if s.section_id else '',
                     'Yes' if batch and batch.pk in admitted else 'No', 'Yes' if batch and batch.pk in outgoing else 'No'))
    return rows


def teacher_rows():
    return [(t.employee_id or '', '%s %s' % (t.admin.first_name, t.admin.last_name), t.department.name if t.department_id else '')
            for t in teachers().select_related('admin', 'department').order_by('department__name', 'admin__last_name')]


def scholarship_rows(year):
    rows = defaultdict(int)
    names = {}
    for entry in _scholarship_entries(year).select_related('student__admin'):
        concession = entry.concession or entry.reverses.concession
        key = (entry.student_id, concession.get_reason_display(), 'Government' if concession.reason == 'government' else 'College')
        rows[key] += -entry.amount
        names[entry.student_id] = entry.student
    out = []
    for (student_id, reason, group), paise in sorted(rows.items(), key=lambda kv: (kv[0][2], str(names[kv[0][0]]))):
        if paise > 0:
            student = names[student_id]
            out.append((group, student.roll_number or '', '%s %s' % (student.admin.first_name, student.admin.last_name), reason,
                        Decimal(paise) / 100))
    return out


def attainment_rows(year):
    """Per class of the year: CO levels and course PO values, live with the current rule (N11)."""
    from obe import services as obe
    rows, outcome_codes = [], []
    for offering in offerings(year).select_related('subject', 'section__batch__programme', 'term').order_by('term__start_date', 'subject__code'):
        data = obe.offering_attainment(offering)
        values = {o.code: data['values'].get(o.pk) for o in data['outcomes']}
        for code in values:
            if code not in outcome_codes:
                outcome_codes.append(code)
        levels = ', '.join('%s: %s' % (co.code, data['results'][co.pk].level if data['results'][co.pk].level is not None else '-')
                           for co in data['cos'])
        rows.append((offering.term.name, offering.subject.code, offering.subject.name, str(offering.section),
                     data['students'], levels or 'no COs', values))
    return outcome_codes, rows


def batch_attainment_rows(year):
    from obe import services as obe
    out = []
    for batch in outgoing_batches(year):
        data = obe.batch_attainment(batch)
        out.append((batch, [(o.code, data['direct'].get(o.pk)) for o in data['outcomes']]))
    return out
