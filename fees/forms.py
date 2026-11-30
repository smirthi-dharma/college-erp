from decimal import Decimal

from django import forms
from django.utils import timezone

from academics.models import Batch

from .models import Concession, FeeHead, FeeSettings, FeeStructure, Instalment, Receipt
from .services import to_paise


class RupeeField(forms.DecimalField):
    """Rupees with up to two decimals in the form; paise (int) in cleaned_data."""

    def __init__(self, *args, allow_zero=False, **kwargs):
        kwargs.setdefault('max_digits', 12)
        kwargs.setdefault('decimal_places', 2)
        kwargs.setdefault('min_value', Decimal('0') if allow_zero else Decimal('0.01'))
        super().__init__(*args, **kwargs)

    def clean(self, value):
        value = super().clean(value)
        return None if value is None else to_paise(value)

    def prepare_value(self, value):
        return value


class StyledForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault('class', 'form-check-input' if isinstance(f.widget, forms.CheckboxInput) else 'form-control')


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault('class', 'form-check-input' if isinstance(f.widget, forms.CheckboxInput) else 'form-control')


class HeadForm(StyledModelForm):
    class Meta:
        model = FeeHead
        fields = ['name', 'order', 'optional']


class SettingsForm(StyledModelForm):
    class Meta:
        model = FeeSettings
        fields = ['receipt_prefix', 'college_address', 'parent_links']


class StructureForm(StyledForm):
    name = forms.CharField(max_length=100)
    batch = forms.ModelChoiceField(queryset=Batch.objects.select_related('programme').order_by('programme__name', '-start_year'))
    fine_kind = forms.ChoiceField(choices=FeeStructure.FINE_KINDS)
    fine_amount = RupeeField(allow_zero=True, required=False, label='Fine (Rs, flat or per day)')
    fine_cap = RupeeField(allow_zero=True, required=False, label='Most fine per instalment (Rs, per-day fines; empty = no limit)')

    def __init__(self, *args, structure=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.structure = structure
        taken = FeeStructure.objects.exclude(pk=getattr(structure, 'pk', None)).values('batch_id')
        self.fields['batch'].queryset = self.fields['batch'].queryset.exclude(pk__in=taken)

    def clean(self):
        data = super().clean()
        kind, amount = data.get('fine_kind'), data.get('fine_amount') or 0
        if kind != FeeStructure.FINE_NONE and amount <= 0:
            self.add_error('fine_amount', 'Enter the fine amount.')
        data['fine_amount'] = amount if kind != FeeStructure.FINE_NONE else 0
        data['fine_cap'] = (data.get('fine_cap') or 0) if kind == FeeStructure.FINE_PER_DAY else 0
        return data


class InstalmentForm(StyledForm):
    name = forms.CharField(max_length=60)
    due_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))

    def __init__(self, *args, heads=(), initial_amounts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.heads = list(heads)
        for head in self.heads:
            self.fields['head_%d' % head.pk] = RupeeField(allow_zero=True, required=False, label='%s (Rs)' % head.name,
                                                         initial=(initial_amounts or {}).get(head.pk))
            self.fields['head_%d' % head.pk].widget.attrs['class'] = 'form-control'

    def amounts(self):
        return {head: self.cleaned_data.get('head_%d' % head.pk) or 0 for head in self.heads}

    def clean(self):
        data = super().clean()
        if not self.errors and not any(self.amounts().values()):
            raise forms.ValidationError('Enter an amount for at least one head.')
        return data


class PaymentForm(StyledForm):
    amount = RupeeField(label='Amount (Rs)')
    mode = forms.ChoiceField(choices=Receipt.COUNTER_MODES)
    reference = forms.CharField(max_length=100, required=False, label='Cheque / DD / transaction number')
    paid_on = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), label='Paid on')

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('initial', {}).setdefault('paid_on', timezone.localdate())
        super().__init__(*args, **kwargs)
        self.fields['amount'].widget.attrs.update({'inputmode': 'decimal', 'autofocus': 'autofocus'})


class ConcessionForm(StyledForm):
    kind = forms.ChoiceField(choices=Concession.KINDS)
    percent = forms.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal('0.01'), max_value=Decimal('100'), required=False)
    amount = RupeeField(required=False, label='Amount (Rs, per instalment)')
    head = forms.ModelChoiceField(queryset=FeeHead.objects.all(), required=False, empty_label='Every head')
    instalment = forms.ModelChoiceField(queryset=Instalment.objects.none(), required=False, empty_label='Every instalment')
    reason = forms.ChoiceField(choices=Concession.REASONS)
    note = forms.CharField(max_length=300, required=False)

    def __init__(self, *args, structure=None, **kwargs):
        super().__init__(*args, **kwargs)
        if structure is not None:
            self.fields['instalment'].queryset = structure.instalments.all()

    def clean(self):
        data = super().clean()
        kind = data.get('kind')
        if kind == Concession.PERCENT and not data.get('percent'):
            self.add_error('percent', 'Enter the percent.')
        if kind == Concession.AMOUNT:
            if not data.get('amount'):
                self.add_error('amount', 'Enter the amount.')
            if not data.get('head'):
                self.add_error('head', 'A fixed amount needs one head.')
        if kind == Concession.PERCENT:
            data['amount'] = None
        else:
            data['percent'] = None
        return data


class ReasonForm(StyledForm):
    note = forms.CharField(max_length=300, label='Reason')


class WaiverForm(StyledForm):
    instalment = forms.ModelChoiceField(queryset=Instalment.objects.none())
    amount = RupeeField(label='Fine to waive (Rs)')
    note = forms.CharField(max_length=300, label='Reason')

    def __init__(self, *args, instalments=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['instalment'].queryset = Instalment.objects.filter(pk__in=[i.pk for i in instalments])
