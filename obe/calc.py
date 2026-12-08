"""The attainment calculation as pure functions: no database, every parameter from the rule (docs/CO_PO_ACCEPTANCE.md).

1. A student's score for a CO = sum(marks x share) / sum(max marks x share) x 100 over the questions tagged to that CO.
   Absent: left out of that question, or counted as zero (rule). A mark not entered yet is left out and counted as missing.
2. A student attains a CO when the score is at or above the threshold ("fixed"), or above the CO's class average.
3. CO attainment = attained / counted students in percent; the level comes from the rule's bands.
4. A course's value for a PO = correlation-weighted (or simple) average of the levels of its COs mapped to that PO.
5. Programme (batch) direct attainment of a PO = simple average of the course values of the courses addressing it.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

TWO = Decimal('0.01')
HUNDRED = Decimal('100')


def r2(value):
    return None if value is None else Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


@dataclass
class COResult:
    co: object
    counted: int = 0
    attained: int = 0
    missing: int = 0
    class_average: Decimal = None
    percent: Decimal = None
    level: int = None
    scores: dict = field(default_factory=dict)  # student id -> score %


def co_attainment(cos, questions, students, marks, rule):
    """cos: [co id]; questions: [(question id, max marks, {co id: share})]; students: [student id];
    marks: {(student id, question id): (marks or None, absent)}. Returns {co id: COResult}."""
    from .models import AttainmentRule
    results = {}
    for co in cos:
        res = COResult(co=co)
        tagged = [(qid, Decimal(mx), Decimal(shares[co])) for qid, mx, shares in questions if shares.get(co)]
        for student in students:
            got = top = Decimal('0')
            for qid, mx, share in tagged:
                entry = marks.get((student, qid))
                if entry is None or (entry[0] is None and not entry[1]):
                    res.missing += 1
                    continue
                value, absent = entry
                if absent:
                    if rule.absent_policy != AttainmentRule.ZERO:
                        continue
                    value = Decimal('0')
                got += Decimal(value) * share
                top += mx * share
            if top:
                res.scores[student] = got / top * HUNDRED
        res.counted = len(res.scores)
        if res.counted:
            res.class_average = sum(res.scores.values()) / res.counted
            if rule.target_mode == AttainmentRule.CLASS_AVERAGE:
                res.attained = sum(1 for s in res.scores.values() if s > res.class_average)
            else:
                res.attained = sum(1 for s in res.scores.values() if s >= Decimal(rule.threshold_pct))
            percent = Decimal(res.attained) * HUNDRED / res.counted
            res.level = rule.level_for(percent)
            res.percent = r2(percent)
            res.class_average = r2(res.class_average)
        results[co] = res
    return results


def course_po_values(levels, mapping, rule):
    """levels: {co id: level or None}; mapping: {(co id, outcome id): strength}. Returns {outcome id: value}."""
    from .models import AttainmentRule
    per_outcome = {}
    for (co, outcome), strength in mapping.items():
        if levels.get(co) is not None:
            per_outcome.setdefault(outcome, []).append((levels[co], strength))
    values = {}
    for outcome, pairs in per_outcome.items():
        if rule.course_po_formula == AttainmentRule.SIMPLE:
            values[outcome] = r2(Decimal(sum(level for level, _s in pairs)) / len(pairs))
        else:
            values[outcome] = r2(Decimal(sum(level * s for level, s in pairs)) / sum(s for _l, s in pairs))
    return values


def programme_po_values(course_values):
    """course_values: [{outcome id: value}] one per course. Simple average over the courses addressing each outcome."""
    collected = {}
    for values in course_values:
        for outcome, value in values.items():
            if value is not None:
                collected.setdefault(outcome, []).append(value)
    return {outcome: r2(sum(vals) / len(vals)) for outcome, vals in collected.items()}
