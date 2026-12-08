from django import forms

from main_app.models import Student

from .models import DataRequest, PrivacySettings


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class SettingsForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PrivacySettings
        fields = ['officer_name', 'officer_email', 'officer_phone', 'response_days', 'notice_extra']
        widgets = {'notice_extra': forms.Textarea(attrs={'rows': 4})}


class RequestForm(BootstrapMixin, forms.ModelForm):
    """A request the office records for someone (a parent by e-mail or on paper, a student at the counter)."""
    student = forms.ModelChoiceField(queryset=Student.objects.none(), required=False,
                                     help_text='Whose data it is about. Leave empty for a general grievance.')

    class Meta:
        model = DataRequest
        fields = ['student', 'kind', 'requester_name', 'relation', 'channel', 'received_on', 'request_text']
        widgets = {'request_text': forms.Textarea(attrs={'rows': 4}), 'received_on': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['student'].queryset = Student.objects.select_related('admin').filter(erasure__isnull=True).order_by(
            'admin__last_name', 'admin__first_name')
        self.fields['student'].label_from_instance = lambda s: '%s (%s)' % (s, s.roll_number or s.admin.email)
        self.fields['channel'].choices = [c for c in DataRequest.CHANNELS if c[0] != DataRequest.PORTAL]

    def clean(self):
        data = super().clean()
        if data.get('kind') != DataRequest.GRIEVANCE and not data.get('student'):
            self.add_error('student', 'Choose the student this request is about.')
        return data


class OwnRequestForm(BootstrapMixin, forms.ModelForm):
    """A request a student raises from their own page."""
    class Meta:
        model = DataRequest
        fields = ['kind', 'request_text']
        widgets = {'request_text': forms.Textarea(attrs={'rows': 4})}
        labels = {'kind': 'What would you like?', 'request_text': 'Details'}
        help_texts = {'request_text': 'For a correction, say what is wrong and what it should be.'}


class DecisionForm(BootstrapMixin, forms.Form):
    status = forms.ChoiceField(choices=DataRequest.STATUSES[1:])
    resolution = forms.CharField(label='Answer / note', required=False, max_length=3000, widget=forms.Textarea(attrs={'rows': 3}))

    def clean(self):
        data = super().clean()
        if data.get('status') in (DataRequest.COMPLETED, DataRequest.REFUSED) and not (data.get('resolution') or '').strip():
            self.add_error('resolution', 'Say what was done, or why it is refused (the requester is told this).')
        return data


class EraseForm(forms.Form):
    confirm = forms.CharField(label='Type the roll number (or e-mail) to confirm', max_length=254,
                              widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'off'}))
