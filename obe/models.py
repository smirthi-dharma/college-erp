"""Outcome-based education: POs/PSOs, COs, the CO-PO map, attainment rules, assessments, questions and marks.

See docs/CO_PO_ACCEPTANCE.md. Nothing about thresholds, bands or formulas is hard-coded: the calculation reads an
AttainmentRule. Every model here is audited (AUDIT_APPS).
"""
import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

REFERENCE = json.loads((Path(__file__).parent / 'reference.json').read_text(encoding='utf-8'))
DEFAULT_PO_SET = 'NBA_UG_ENGG_GAPC4'
BLOOM = [(b['code'], '%s %s' % (b['code'], b['name'])) for b in REFERENCE['bloom_levels']]
MAX_PSOS, PSO_WARN, CO_WARN = 4, 3, 6


class ProgrammeOutcome(models.Model):
    """A PO of a prescribed set (po_set filled, programme empty, read-only) or a programme's own PSO (the other way round)."""
    PO, PSO = 'PO', 'PSO'
    KINDS = [(PO, 'PO'), (PSO, 'PSO')]

    po_set = models.CharField(max_length=40, blank=True)
    programme = models.ForeignKey('academics.Programme', null=True, blank=True, on_delete=models.CASCADE)
    kind = models.CharField(max_length=3, choices=KINDS)
    code = models.CharField(max_length=10)
    title = models.CharField(max_length=120)
    statement = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['kind', 'order', 'code']
        constraints = [
            models.UniqueConstraint(fields=['po_set', 'code'], condition=Q(kind='PO'), name='obe_po_unique_in_set'),
            models.UniqueConstraint(fields=['programme', 'code'], condition=Q(kind='PSO'), name='obe_pso_unique_in_programme'),
            models.CheckConstraint(condition=(Q(kind='PO', programme__isnull=True) & ~Q(po_set=''))
                                   | Q(kind='PSO', programme__isnull=False, po_set=''), name='obe_po_or_pso_shape'),
        ]

    def __str__(self):
        return self.code


class RegulationOutcomes(models.Model):
    """Which prescribed PO set a regulation uses (GAPC 4.0 by default)."""
    regulation = models.OneToOneField('academics.Regulation', on_delete=models.CASCADE)
    po_set = models.CharField(max_length=40, default=DEFAULT_PO_SET,
                              choices=[(k, v['framework']) for k, v in REFERENCE['po_sets'].items()])

    def __str__(self):
        return '%s: %s' % (self.regulation, self.po_set)


def po_set_for(regulation_id):
    row = RegulationOutcomes.objects.filter(regulation_id=regulation_id).first()
    return row.po_set if row else DEFAULT_PO_SET


def outcomes_for(programme_id, regulation_id):
    """POs of the regulation's set, then the programme's PSOs."""
    return ProgrammeOutcome.objects.filter(Q(kind=ProgrammeOutcome.PO, po_set=po_set_for(regulation_id))
                                           | Q(kind=ProgrammeOutcome.PSO, programme_id=programme_id))


class CourseOutcome(models.Model):
    subject = models.ForeignKey('academics.Subject', on_delete=models.CASCADE, related_name='course_outcomes')
    code = models.CharField(max_length=10)
    statement = models.TextField()
    bloom_level = models.CharField(max_length=2, choices=BLOOM, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'code']
        constraints = [models.UniqueConstraint(fields=['subject', 'code'], name='obe_co_unique_in_subject')]

    def __str__(self):
        return self.code


class CoPoMap(models.Model):
    """One cell of the course articulation matrix. "-" (no correlation) is no row, never 0."""
    course_outcome = models.ForeignKey(CourseOutcome, on_delete=models.CASCADE, related_name='mappings')
    outcome = models.ForeignKey(ProgrammeOutcome, on_delete=models.PROTECT)
    strength = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['course_outcome', 'outcome'], name='obe_copo_unique_pair'),
            models.CheckConstraint(condition=Q(strength__gte=1, strength__lte=3), name='obe_copo_strength_1_3'),
        ]

    def __str__(self):
        return '%s-%s: %s' % (self.course_outcome_id, self.outcome_id, self.strength)

    def clean(self):
        subject = self.course_outcome.subject
        if not outcomes_for(subject.programme_id, subject.regulation_id).filter(pk=self.outcome_id).exists():
            raise ValidationError("This PO/PSO is not in the subject's regulation or programme.")


class AttainmentRule(models.Model):
    """Versioned per regulation: a change is a new row, so every result can name the rule it used. Never edited."""
    FIXED, CLASS_AVERAGE = 'fixed', 'class_average'
    MODES = [(FIXED, 'Score at or above a fixed % of the marks'), (CLASS_AVERAGE, 'Score above the class average')]
    EXCLUDE, ZERO = 'exclude', 'zero'
    ABSENT = [(EXCLUDE, 'Left out'), (ZERO, 'Counted as zero')]
    WEIGHTED, SIMPLE = 'weighted', 'simple'
    FORMULAS = [(WEIGHTED, 'Correlation-weighted average of CO levels'), (SIMPLE, 'Simple average of CO levels')]
    PCT = [MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))]

    regulation = models.ForeignKey('academics.Regulation', on_delete=models.CASCADE, null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    target_mode = models.CharField(max_length=15, choices=MODES, default=FIXED)
    threshold_pct = models.DecimalField('target (% of marks)', max_digits=5, decimal_places=2, default=Decimal('60'), validators=PCT)
    level3_pct = models.DecimalField('level 3 from (% of students)', max_digits=5, decimal_places=2, default=Decimal('70'), validators=PCT)
    level2_pct = models.DecimalField('level 2 from (% of students)', max_digits=5, decimal_places=2, default=Decimal('60'), validators=PCT)
    level1_pct = models.DecimalField('level 1 from (% of students)', max_digits=5, decimal_places=2, default=Decimal('50'), validators=PCT)
    absent_policy = models.CharField(max_length=10, choices=ABSENT, default=EXCLUDE)
    course_po_formula = models.CharField(max_length=10, choices=FORMULAS, default=WEIGHTED)
    po_target = models.DecimalField('PO target level', max_digits=3, decimal_places=2, default=Decimal('2.00'),
                                    validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('3'))])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['regulation', 'version'], name='obe_rule_version_unique')]

    def __str__(self):
        return 'v%s' % self.version if self.pk else 'defaults'

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('An attainment rule is never edited: save a new version.')
        super().save(*args, **kwargs)

    def clean(self):
        if not (self.level1_pct <= self.level2_pct <= self.level3_pct):
            raise ValidationError('The bands must rise: level 1 <= level 2 <= level 3.')

    def level_for(self, percent):
        for level, floor in ((3, self.level3_pct), (2, self.level2_pct), (1, self.level1_pct)):
            if percent >= floor:
                return level
        return 0

    def as_dict(self):
        return {f: str(getattr(self, f)) for f in ('version', 'target_mode', 'threshold_pct', 'level3_pct', 'level2_pct',
                                                     'level1_pct', 'absent_policy', 'course_po_formula', 'po_target')}


def rule_for(regulation_id):
    """The latest saved version, or the unsaved defaults (docs/CO_PO_ACCEPTANCE.md, C3-C6)."""
    return (AttainmentRule.objects.filter(regulation_id=regulation_id).order_by('-version').first()
            or AttainmentRule(regulation_id=regulation_id, version=0))


class Assessment(models.Model):
    TEST, ASSIGNMENT, QUIZ, LAB = 'test', 'assignment', 'quiz', 'lab'
    KINDS = [(TEST, 'Internal test'), (ASSIGNMENT, 'Assignment'), (QUIZ, 'Quiz'), (LAB, 'Lab')]
    DRAFT, LOCKED = 'draft', 'locked'
    STATUSES = [(DRAFT, 'Open'), (LOCKED, 'Locked')]

    offering = models.ForeignKey('academics.SubjectOffering', on_delete=models.PROTECT, related_name='assessments')
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=12, choices=KINDS, default=TEST)
    held_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default=DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    locked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['held_on', 'pk']
        constraints = [models.UniqueConstraint(fields=['offering', 'name'], name='obe_assessment_name_unique')]

    def __str__(self):
        return self.name

    @property
    def locked(self):
        return self.status == self.LOCKED

    @property
    def max_marks(self):
        return sum((q.max_marks for q in self.questions.all()), Decimal('0'))


class Question(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='questions')
    label = models.CharField(max_length=12)
    max_marks = models.DecimalField(max_digits=6, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    bloom_level = models.CharField(max_length=2, choices=BLOOM, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'pk']
        constraints = [models.UniqueConstraint(fields=['assessment', 'label'], name='obe_question_label_unique'),
                       models.CheckConstraint(condition=Q(max_marks__gt=0), name='obe_question_max_positive')]

    def __str__(self):
        return self.label


class QuestionCO(models.Model):
    """The share (percent) of a question's marks that counts for a CO. A question's shares add up to 100."""
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='co_shares')
    course_outcome = models.ForeignKey(CourseOutcome, on_delete=models.PROTECT)
    share = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=['question', 'course_outcome'], name='obe_question_co_unique'),
                       models.CheckConstraint(condition=Q(share__gte=1, share__lte=100), name='obe_share_1_100')]

    def __str__(self):
        return '%s%%' % self.share

    def clean(self):
        if self.course_outcome.subject_id != self.question.assessment.offering.subject_id:
            raise ValidationError("A question can only be tagged with its own subject's COs.")


class Mark(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='marks')
    student = models.ForeignKey('main_app.Student', on_delete=models.CASCADE)
    marks = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    absent = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['question', 'student'], name='obe_mark_unique'),
                       models.CheckConstraint(condition=Q(marks__isnull=True) | Q(marks__gte=0), name='obe_mark_not_negative'),
                       models.CheckConstraint(condition=Q(absent=False) | Q(marks__isnull=True), name='obe_absent_has_no_mark')]

    def __str__(self):
        return 'AB' if self.absent else str(self.marks)


class MarkChange(models.Model):
    """Why the college admin changed a mark after the assessment was locked (the change itself is in the audit log)."""
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='changes')
    reason = models.CharField(max_length=300)
    changed = models.PositiveIntegerField()
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    changed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.reason


class AttainmentSnapshot(models.Model):
    """Accreditation evidence: the numbers as shown, with the rule they used and a hash of every input."""
    offering = models.ForeignKey('academics.SubjectOffering', on_delete=models.PROTECT, related_name='attainment_snapshots')
    rule_version = models.PositiveIntegerField()
    rule = models.JSONField()
    results = models.JSONField()
    inputs_hash = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return 'Snapshot #%s' % self.pk
