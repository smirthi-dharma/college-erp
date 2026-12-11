from django import forms

from .models import DigestSettings


class SettingsForm(forms.ModelForm):
    access_token = forms.CharField(
        required=False, widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'off'}),
        help_text='Only needed if this college uses its own WhatsApp number. Leave blank to keep the saved one.')
    clear_attention = forms.BooleanField(required=False, label='The problem is fixed: let the digest run again')

    class Meta:
        model = DigestSettings
        fields = ['enabled', 'dry_run', 'send_time', 'default_language', 'primary_guardian_only', 'retention_months', 'phone_number_id',
                  'fee_enabled', 'fee_dry_run', 'fee_send_time', 'fee_days_before', 'fee_every_days', 'fee_max_overdue',
                  'marks_enabled', 'marks_dry_run', 'marks_send_time', 'marks_lookback_days']
        widgets = {'send_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
                   'fee_send_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
                   'marks_send_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'})}

    FEE_FIELDS = ('fee_send_time', 'fee_days_before', 'fee_every_days', 'fee_max_overdue', 'marks_send_time', 'marks_lookback_days')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.FEE_FIELDS:  # a form posted without them (older page) keeps the saved values
            self.fields[name].required = False

    def clean(self):
        data = super().clean()
        for name in self.FEE_FIELDS:
            if data.get(name) in (None, ''):
                data[name] = getattr(self.instance, name)
        has_token = bool(data.get('access_token'))
        if data.get('phone_number_id') and not has_token:
            from .models import CollegeSecret
            if not CollegeSecret.objects.filter(name='whatsapp_access_token').exists():
                self.add_error('access_token', 'A phone number id needs its access token.')
        return data
