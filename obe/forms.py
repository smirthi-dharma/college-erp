from django import forms
from django.core.exceptions import ValidationError

from .models import BLOOM, Assessment, AttainmentRule, CourseOutcome, ProgrammeOutcome, Question, RegulationOutcomes


class Styled:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.visible_fields():
            if not isinstance(f.field.widget, forms.CheckboxInput):
                f.field.widget.attrs.setdefault('class', 'form-control')


class RuleForm(Styled, forms.ModelForm):
    class Meta:
        model = AttainmentRule
        fields = ['target_mode', 'threshold_pct', 'level3_pct', 'level2_pct', 'level1_pct', 'absent_policy',
                  'course_po_formula', 'po_target']


class POSetForm(Styled, forms.ModelForm):
    class Meta:
        model = RegulationOutcomes
        fields = ['po_set']
        labels = {'po_set': 'PO set'}


class PSOForm(Styled, forms.ModelForm):
    class Meta:
        model = ProgrammeOutcome
        fields = ['code', 'title', 'statement']
        widgets = {'statement': forms.Textarea(attrs={'rows': 2})}


class COForm(Styled, forms.ModelForm):
    class Meta:
        model = CourseOutcome
        fields = ['code', 'statement', 'bloom_level']
        widgets = {'statement': forms.Textarea(attrs={'rows': 2})}


class AssessmentForm(Styled, forms.ModelForm):
    class Meta:
        model = Assessment
        fields = ['name', 'kind', 'held_on']
        widgets = {'held_on': forms.DateInput(attrs={'type': 'date'})}


class QuestionForm(Styled, forms.ModelForm):
    """Label, marks, Bloom level and one share (%) field per CO of the subject; shares must add up to 100."""

    class Meta:
        model = Question
        fields = ['label', 'max_marks', 'bloom_level']

    def __init__(self, *args, cos=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.cos = list(cos)
        self.fields['bloom_level'].choices = [('', '-')] + BLOOM
        current = {s.course_outcome_id: s.share for s in self.instance.co_shares.all()} if self.instance.pk else {}
        for co in self.cos:
            self.fields['co_%d' % co.pk] = forms.IntegerField(
                label=co.code, required=False, min_value=0, max_value=100, initial=current.get(co.pk),
                widget=forms.NumberInput(attrs={'class': 'form-control', 'style': 'width:5.5em', 'placeholder': '%'}))

    def share_fields(self):
        return [self['co_%d' % co.pk] for co in self.cos]

    def clean(self):
        data = super().clean()
        shares = {co.pk: data.get('co_%d' % co.pk) or 0 for co in self.cos}
        if not self.cos:
            raise ValidationError('Add the course outcomes (COs) of this subject first.')
        if sum(shares.values()) != 100:
            raise ValidationError('The CO shares must add up to 100 (one CO: put 100 against it).')
        self.shares = {co: share for co, share in shares.items() if share}
        return data


class ReasonForm(Styled, forms.Form):
    reason = forms.CharField(max_length=300, help_text='Required: this assessment is locked.')
