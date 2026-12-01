"""The calculation as pure functions (docs/CO_PO_ACCEPTANCE.md, checks 1-6). No database."""
from decimal import Decimal as D

from django.test import SimpleTestCase

from obe import calc
from obe.models import AttainmentRule


def rule(**kw):
    return AttainmentRule(**kw)


def one_question_per_student(scores, maximum=100):
    """Five students, one question of `maximum` marks tagged 100% to CO 1; student i scored scores[i]."""
    questions = [(1, D(maximum), {1: 100})]
    students = list(range(len(scores)))
    marks = {(s, 1): (D(v), False) for s, v in enumerate(scores)}
    return questions, students, marks


class GoldenExampleTests(SimpleTestCase):
    def test_check_1_co_level_and_course_po_value(self):
        questions, students, marks = one_question_per_student([80, 70, 55, 40, 65])
        res = calc.co_attainment([1], questions, students, marks, rule())[1]
        self.assertEqual((res.counted, res.attained, res.percent, res.level), (5, 3, D('60.00'), 2))
        values = calc.course_po_values({1: 2, 2: 3, 3: 1}, {(1, 'PO1'): 3, (2, 'PO1'): 2, (3, 'PO1'): 1}, rule())
        self.assertEqual(values, {'PO1': D('2.17')})

    def test_check_2_changing_the_rule_changes_the_result(self):
        questions, students, marks = one_question_per_student([80, 70, 55, 40, 65])
        self.assertEqual(calc.co_attainment([1], questions, students, marks, rule(threshold_pct=D('50')))[1].attained, 4)
        self.assertEqual(calc.co_attainment([1], questions, students, marks, rule(level2_pct=D('65')))[1].level, 1)
        self.assertEqual(calc.co_attainment([1], questions, students, marks, rule(level3_pct=D('60')))[1].level, 3)
        simple = calc.course_po_values({1: 2, 2: 3, 3: 1}, {(1, 'PO1'): 3, (2, 'PO1'): 2, (3, 'PO1'): 1},
                                       rule(course_po_formula=AttainmentRule.SIMPLE))
        self.assertEqual(simple, {'PO1': D('2.00')})

    def test_a_level_needs_the_band_reached_exactly_or_more(self):
        r = rule()
        self.assertEqual([r.level_for(D(p)) for p in ('70', '69.99', '60', '50', '49.99')], [3, 2, 2, 1, 0])


class SplitAbsentMissingTests(SimpleTestCase):
    def test_check_3_a_question_split_60_40_counts_its_marks_60_40(self):
        # Q1: 10 marks, 60% CO1 / 40% CO2. Q2: 10 marks, all CO2. Student scored 5 on Q1 and 10 on Q2.
        questions = [(1, D(10), {1: 60, 2: 40}), (2, D(10), {2: 100})]
        marks = {(7, 1): (D(5), False), (7, 2): (D(10), False)}
        res = calc.co_attainment([1, 2], questions, [7], marks, rule())
        self.assertEqual(res[1].scores[7], D(50))  # 5*60 / 10*60
        self.assertEqual(res[2].scores[7], (D(5) * 40 + D(10) * 100) / (D(10) * 40 + D(10) * 100) * 100)  # 1200/1400

    def test_check_4_absent_is_left_out_or_zero_as_the_rule_says(self):
        questions = [(1, D(10), {1: 100}), (2, D(10), {1: 100})]
        marks = {(1, 1): (D(8), False), (1, 2): (None, True)}
        left_out = calc.co_attainment([1], questions, [1], marks, rule())[1]
        zero = calc.co_attainment([1], questions, [1], marks, rule(absent_policy=AttainmentRule.ZERO))[1]
        self.assertEqual((left_out.scores[1], zero.scores[1]), (D(80), D(40)))
        self.assertEqual((left_out.level, zero.level), (3, 0))

    def test_check_4_absent_from_everything_is_not_counted_and_missing_marks_are_reported(self):
        questions = [(1, D(10), {1: 100})]
        marks = {(1, 1): (None, True), (2, 1): (D(9), False)}  # student 3 has nothing entered
        res = calc.co_attainment([1], questions, [1, 2, 3], marks, rule())[1]
        self.assertEqual((res.counted, res.attained, res.missing), (1, 1, 1))

    def test_check_5_class_average_mode(self):
        questions, students, marks = one_question_per_student([80, 70, 55, 40, 65])  # average 62
        res = calc.co_attainment([1], questions, students, marks, rule(target_mode=AttainmentRule.CLASS_AVERAGE))[1]
        self.assertEqual((res.class_average, res.attained, res.level), (D('62.00'), 3, 2))

    def test_a_co_with_no_questions_has_no_level_and_is_left_out_of_course_values(self):
        questions, students, marks = one_question_per_student([80])
        res = calc.co_attainment([1, 2], questions, students, marks, rule())
        self.assertIsNone(res[2].level)
        values = calc.course_po_values({1: res[1].level, 2: res[2].level}, {(1, 'PO1'): 1, (2, 'PO1'): 3, (2, 'PO2'): 3}, rule())
        self.assertEqual(values, {'PO1': D('3.00')})


class ProgrammeTests(SimpleTestCase):
    def test_check_6_programme_value_is_the_simple_average_of_the_courses_addressing_the_po(self):
        direct = calc.programme_po_values([{'PO1': D('2.17'), 'PO2': D('3')}, {'PO1': D('1.5')}, {}])
        self.assertEqual(direct, {'PO1': D('1.84'), 'PO2': D('3.00')})  # (2.17 + 1.5) / 2 = 1.835 -> 1.84
