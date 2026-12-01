"""Gathering the inputs for the calculation (a fixed number of queries), saving marks, snapshots and batch attainment."""
import hashlib
import json
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from academics.models import Enrolment, SubjectOffering
from audit_trail.bulk import bulk_create_audited

from . import calc
from .models import (
    Assessment,
    AttainmentSnapshot,
    CoPoMap,
    CourseOutcome,
    Mark,
    MarkChange,
    Question,
    outcomes_for,
    rule_for,
)

ABSENT_WORDS = {'ab', 'a', 'absent'}


def active_students(offering):
    return list(Enrolment.objects.filter(offering=offering, status=Enrolment.ACTIVE)
                .select_related('student__admin').order_by('student__roll_number', 'student__admin__last_name')
                .values_list('student_id', flat=True))


def offering_attainment(offering):
    """Everything the attainment page and export show for one offering, worked out live from the current rule."""
    subject = offering.subject
    rule = rule_for(subject.regulation_id)
    cos = list(CourseOutcome.objects.filter(subject=subject))
    outcomes = list(outcomes_for(subject.programme_id, subject.regulation_id))
    mapping = {(m.course_outcome_id, m.outcome_id): m.strength
               for m in CoPoMap.objects.filter(course_outcome__subject=subject)}
    questions = list(Question.objects.filter(assessment__offering=offering).prefetch_related('co_shares'))
    q_input = [(q.pk, q.max_marks, {s.course_outcome_id: s.share for s in q.co_shares.all()}) for q in questions]
    students = active_students(offering)
    marks = {(m.student_id, m.question_id): (m.marks, m.absent)
             for m in Mark.objects.filter(question__in=questions, student_id__in=students)}
    results = calc.co_attainment([c.pk for c in cos], q_input, students, marks, rule)
    values = calc.course_po_values({co: r.level for co, r in results.items()}, mapping, rule)
    untagged = sum(1 for _q, _m, shares in q_input if not shares)
    return {
        'rule': rule, 'cos': cos, 'outcomes': outcomes, 'mapping': mapping, 'results': results, 'values': values,
        'students': len(students), 'questions': len(questions), 'untagged': untagged,
        'missing': sum(1 for s in students for q in questions if marks.get((s, q.pk), (None, False)) == (None, False)),
        'inputs_hash': _hash(rule, q_input, students, marks, mapping),
    }


def _hash(rule, questions, students, marks, mapping):
    data = {'rule': rule.as_dict(), 'questions': [[q, str(m), sorted(s.items())] for q, m, s in sorted(questions)],
            'students': sorted(students), 'marks': sorted([s, q, str(m), a] for (s, q), (m, a) in marks.items()),
            'mapping': sorted([c, o, v] for (c, o), v in mapping.items())}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def results_as_json(data):
    return {
        'cos': [{'code': co.code, 'counted': data['results'][co.pk].counted, 'attained': data['results'][co.pk].attained,
                 'percent': str(data['results'][co.pk].percent), 'level': data['results'][co.pk].level} for co in data['cos']],
        'course_values': {o.code: str(data['values'][o.pk]) for o in data['outcomes'] if o.pk in data['values']},
    }


@transaction.atomic
def save_snapshot(offering, user):
    data = offering_attainment(offering)
    return AttainmentSnapshot.objects.create(offering=offering, rule_version=data['rule'].version, rule=data['rule'].as_dict(),
                                             results=results_as_json(data), inputs_hash=data['inputs_hash'], created_by=user)


def batch_attainment(batch):
    """Direct PO/PSO attainment of a batch: per course values, then the simple average per outcome."""
    offerings = list(SubjectOffering.objects.filter(section__batch=batch).select_related('subject', 'section', 'term')
                     .order_by('subject__semester', 'subject__code', 'section__name'))
    rows = []
    for offering in offerings:
        data = offering_attainment(offering)
        rows.append((offering, data['values']))
    outcomes = list(outcomes_for(batch.programme_id, batch.regulation_id))
    direct = calc.programme_po_values([values for _o, values in rows])
    return {'rows': rows, 'outcomes': outcomes, 'direct': direct, 'rule': rule_for(batch.regulation_id)}


# --- marks entry -----------------------------------------------------------------------------------------------------

def parse_mark(text, maximum):
    """'' -> not entered, 'AB' -> absent, else a number between 0 and the maximum. Returns ((marks, absent), error)."""
    text = (text or '').strip()
    if not text:
        return (None, False), None
    if text.lower() in ABSENT_WORDS:
        return (None, True), None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, 'not a number'
    if not value.is_finite() or value < 0:
        return None, 'below zero'
    if value > maximum:
        return None, 'above the maximum %s' % maximum.normalize()
    if value != value.quantize(Decimal('0.01')):
        return None, 'more than two decimals'
    return (value.quantize(Decimal('0.01')), False), None


@transaction.atomic
def save_marks(assessment, entries, user, reason=''):
    """entries: {(student id, question id): (marks, absent)}. Only changed cells are written. Returns the number changed."""
    assessment = Assessment.objects.select_for_update().get(pk=assessment.pk)
    existing = {(m.student_id, m.question_id): m for m in Mark.objects.filter(question__assessment=assessment)}
    new, changed = [], 0
    for (student, question), (value, absent) in entries.items():
        mark = existing.get((student, question))
        if mark is None:
            if value is not None or absent:
                new.append(Mark(student_id=student, question_id=question, marks=value, absent=absent))
        elif (mark.marks, mark.absent) != (value, absent):
            mark.marks, mark.absent = value, absent
            mark.save()
            changed += 1
    bulk_create_audited(Mark, new)
    changed += len(new)
    if assessment.locked and changed:
        MarkChange.objects.create(assessment=assessment, reason=reason[:300], changed=changed, changed_by=user)
    return changed


def lock(assessment, user):
    assessment.status, assessment.locked_by, assessment.locked_at = Assessment.LOCKED, user, timezone.now()
    assessment.save()


def unlock(assessment):
    assessment.status, assessment.locked_by, assessment.locked_at = Assessment.DRAFT, None, None
    assessment.save()
