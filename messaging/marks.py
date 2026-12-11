"""Which internal marks each guardian should be told on a day (docs/MARKS_ALERTS_ACCEPTANCE.md, M2, M6, M7).

Reading only: nothing is sent or written here. messaging.services builds the messages and records what was told.
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from obe.models import Assessment, Mark

from . import texts
from .digest import one_line
from .models import DigestRun, MarksNotice

MAX_LINE = 600  # one child's part of the message (the whole list is cut to digest.MAX_SUMMARY)


@dataclass
class Item:
    assessment: Assessment
    total: Decimal | None  # None = absent
    max_marks: Decimal
    corrected: bool


def cutoff(day, lookback_days):
    """Assessments locked (or corrected) at or after this moment count: midnight India time, `lookback_days` before `day`."""
    start = day - datetime.timedelta(days=lookback_days)
    return timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))


def candidates(day, lookback_days):
    since = cutoff(day, lookback_days)
    return (Assessment.objects.filter(status=Assessment.LOCKED)
            .filter(Q(locked_at__gte=since) | Q(changes__changed_at__gte=since)).distinct()
            .select_related('offering__subject').prefetch_related('questions').order_by('locked_at', 'pk'))


def totals(assessment):
    """{student_id: total or None (absent)}. Absent for every entered question = absent; a student with nothing entered is left out."""
    sums, entered, absent = defaultdict(Decimal), set(), defaultdict(bool)
    for student_id, marks, is_absent in Mark.objects.filter(question__assessment=assessment).values_list('student_id', 'marks', 'absent'):
        if marks is not None:
            sums[student_id] += marks
            entered.add(student_id)
        elif is_absent:
            absent[student_id] = True
    result = {sid: sums[sid] for sid in entered}
    result.update({sid: None for sid in absent if sid not in entered})
    return result


def pending(day, lookback_days, mode):
    """{student: [Item, ...]} of new or corrected marks for active students. A live run compares with what live messages said;
    a dry run also with earlier dry runs (so its report does not repeat itself). A dry run is never 'told' for the live run."""
    from main_app.models import Student
    modes = [DigestRun.LIVE] if mode == DigestRun.LIVE else [DigestRun.LIVE, DigestRun.DRY]
    by_student = defaultdict(list)
    for assessment in candidates(day, lookback_days):
        current = totals(assessment)
        if not current:
            continue
        told = {}
        for n in MarksNotice.objects.filter(assessment=assessment, mode__in=modes).order_by('created_at', 'pk'):
            told[n.student_id] = n.total  # the newest wins
        max_marks = sum((q.max_marks for q in assessment.questions.all()), Decimal('0'))
        for student_id, total in current.items():
            if student_id in told and told[student_id] == total:
                continue
            by_student[student_id].append(Item(assessment, total, max_marks, corrected=student_id in told))
    students = Student.objects.select_related('admin').filter(admin__is_active=True).in_bulk(list(by_student))
    return {students[sid]: items for sid, items in by_student.items() if sid in students}


def number(value):
    return format(value.normalize(), 'f')


def line_for(student, items, language):
    """`Stu One: Maths (MA101) Internal 1 13.5 / 20, Physics (PH101) Quiz 2 absent (corrected)`."""
    parts = []
    for item in items:
        subject = item.assessment.offering.subject
        score = texts.MARKS_ABSENT[language] if item.total is None else '%s / %s' % (number(item.total), number(item.max_marks))
        parts.append('%s (%s) %s %s%s' % (subject.name, subject.code, item.assessment.name, score,
                                          texts.MARKS_CORRECTED[language] if item.corrected else ''))
    name = '%s %s: ' % (student.admin.first_name, student.admin.last_name)
    kept, text = list(parts), name + ', '.join(parts)
    while len(text) > MAX_LINE and len(kept) > 1:  # one child with many assessments: keep whole items, say how many more
        kept.pop()
        text = name + ', '.join(kept) + texts.MORE[language].format(n=len(parts) - len(kept))
    return one_line(text)


def params_for(guardian, students, pending_items, college_name, language):
    from .digest import _fit
    lines = [line_for(s, pending_items[s], language) for s in sorted(students, key=lambda s: (s.admin.first_name, s.admin.last_name, s.pk))]
    return [one_line(guardian.full_name), _fit(lines, language), one_line(college_name)]
