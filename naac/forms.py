from django import forms

from .models import MAX_FIGURE, YearFigure


class FiguresForm(forms.Form):
    """The four figures the ERP does not hold (N7). Empty = not entered."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for code, label in YearFigure.CODES:
            self.fields[code] = forms.IntegerField(label=label, required=False, min_value=0, max_value=MAX_FIGURE,
                                                   widget=forms.NumberInput(attrs={'class': 'form-control', 'inputmode': 'numeric'}))
            self.fields[code + '_note'] = forms.CharField(label='Note', required=False, max_length=200,
                                                          widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Source, e.g. university letter'}))

    def rows(self):
        return [(self[code], self[code + '_note']) for code, _label in YearFigure.CODES]

    def values(self):
        return {code: (self.cleaned_data[code], self.cleaned_data[code + '_note'].strip()) for code, _label in YearFigure.CODES}

    @staticmethod
    def initial_for(saved):
        initial = {}
        for code, figure in saved.items():
            initial[code], initial[code + '_note'] = figure.value, figure.note
        return initial
