from django import forms
from django.utils import timezone

from . import services
from .models import CertificateSettings

W = {'class': 'form-control'}


class BonafideForm(forms.Form):
    purpose = forms.ChoiceField(choices=services.PURPOSES, widget=forms.Select(attrs=W))
    other = forms.CharField(label='Purpose, if other', required=False, max_length=100, widget=forms.TextInput(attrs=W))

    def clean(self):
        data = super().clean()
        if data.get('purpose') == 'other':
            if not (data.get('other') or '').strip():
                self.add_error('other', 'Type the purpose.')
            data['purpose_text'] = (data.get('other') or '').strip()
        else:
            data['purpose_text'] = data.get('purpose', '')
        return data


class TcForm(forms.Form):
    date_of_leaving = forms.DateField(widget=forms.DateInput(attrs=dict(W, type='date')))
    reason = forms.ChoiceField(label='Reason for leaving', choices=services.LEAVING_REASONS, widget=forms.Select(attrs=W))
    other = forms.CharField(label='Reason, if other', required=False, max_length=120, widget=forms.TextInput(attrs=W))
    conduct = forms.CharField(initial='Good', max_length=60, widget=forms.TextInput(attrs=W))
    remarks = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs=W))
    confirm = forms.BooleanField(label='I have seen the warnings above and want to issue the TC', required=False)

    def clean(self):
        data = super().clean()
        if data.get('reason') == 'other':
            if not (data.get('other') or '').strip():
                self.add_error('other', 'Type the reason.')
            data['reason_text'] = (data.get('other') or '').strip()
        else:
            data['reason_text'] = data.get('reason', '')
        leaving = data.get('date_of_leaving')
        if leaving and leaving > timezone.localdate():
            self.add_error('date_of_leaving', 'The date of leaving cannot be in the future.')
        return data


class CancelForm(forms.Form):
    reason = forms.CharField(min_length=5, max_length=300, widget=forms.TextInput(attrs=dict(W, placeholder='Why it is cancelled')))


class SettingsForm(forms.ModelForm):
    class Meta:
        model = CertificateSettings
        fields = ['affiliation', 'address', 'place', 'signatory']
        widgets = {'affiliation': forms.TextInput(attrs=W), 'address': forms.Textarea(attrs=dict(W, rows=3)),
                   'place': forms.TextInput(attrs=W), 'signatory': forms.TextInput(attrs=W)}
