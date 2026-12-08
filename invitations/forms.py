from django import forms
from django.contrib.auth.forms import PasswordResetForm

from academics.models import Section
from main_app.models import CustomUser

from .services import GROUPS


class ResetForm(PasswordResetForm):
    """"Forgot your password?" also for an active account that never had one (V4); never for a switched-off account."""
    def get_users(self, email):
        return (u for u in CustomUser.objects.filter(email__iexact=email, is_active=True) if u.email.lower() == email.lower())


class SendForm(forms.Form):
    group = forms.ChoiceField(choices=GROUPS)
    section = forms.ModelChoiceField(queryset=Section.objects.none(), required=False, empty_label='All sections',
                                     help_text='Only for students.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['section'].queryset = Section.objects.select_related('batch__programme').order_by('batch__programme__code', 'batch__start_year', 'name')
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
