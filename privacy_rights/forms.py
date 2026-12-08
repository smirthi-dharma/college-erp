from django import forms

from main_app.models import Guardian, Student

from .models import CollegePrivacyNotice, DataRightsRequest


class RequestFormBase(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class StudentRequestForm(RequestFormBase):
    class Meta:
        model = DataRightsRequest
        fields = ['request_type', 'request_details']
        widgets = {
            'request_details': forms.Textarea(attrs={'rows': 5, 'maxlength': 2000}),
        }
        labels = {'request_details': 'Details (do not include passwords or payment details)'}

    def clean_request_details(self):
        value = (self.cleaned_data.get('request_details') or '').strip()
        if self.cleaned_data.get('request_type') != DataRightsRequest.ACCESS and not value:
            raise forms.ValidationError('Add a short description so the college can review this request.')
        if len(value) > 2000:
            raise forms.ValidationError('Keep the details under 2,000 characters.')
        return value


class AdminIntakeForm(StudentRequestForm):
    student = forms.ModelChoiceField(
        queryset=Student.objects.select_related('admin').order_by('roll_number', 'pk'),
        required=False, empty_label='Select a student')
    guardian = forms.ModelChoiceField(
        queryset=Guardian.objects.order_by('full_name', 'pk'),
        required=False, empty_label='Select a guardian')
    intake_channel = forms.ChoiceField(choices=[
        (DataRightsRequest.EMAIL, 'Email'),
        (DataRightsRequest.PHONE, 'Phone'),
        (DataRightsRequest.IN_PERSON, 'In person'),
        (DataRightsRequest.ADMIN_ENTERED, 'Entered by college admin'),
    ])

    class Meta(StudentRequestForm.Meta):
        fields = ['student', 'guardian', 'request_type', 'intake_channel', 'request_details']
        labels = {'request_details': 'Request details (avoid unnecessary personal information)'}

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get('student')) == bool(cleaned.get('guardian')):
            raise forms.ValidationError('Select exactly one student or guardian.')
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.student = self.cleaned_data['student']
        instance.guardian = self.cleaned_data['guardian']
        instance.intake_channel = self.cleaned_data['intake_channel']
        if commit:
            instance.save()
        return instance


class RequestReviewForm(RequestFormBase):
    class Meta:
        model = DataRightsRequest
        fields = [
            'identity_status', 'status', 'correction_outcome', 'erasure_review_completed',
            'erasure_review_notes', 'response_summary', 'internal_notes',
        ]
        widgets = {
            'correction_outcome': forms.Select(),
            'erasure_review_notes': forms.Textarea(attrs={'rows': 4, 'maxlength': 4000}),
            'response_summary': forms.Textarea(attrs={'rows': 4, 'maxlength': 2000}),
            'internal_notes': forms.Textarea(attrs={'rows': 4, 'maxlength': 2000}),
        }
        labels = {
            'correction_outcome': 'Correction outcome',
            'erasure_review_completed': 'Retention review completed',
            'erasure_review_notes': 'Retention review basis (college admin only)',
            'response_summary': 'Response visible to the student or guardian',
            'internal_notes': 'Internal notes (college admin only)',
        }
        help_texts = {
            'correction_outcome': 'Records the review result only; this workflow does not change student records.',
            'erasure_review_completed': (
                'Check the college-approved retention schedule for every affected record category.'
            ),
            'erasure_review_notes': (
                'Record the applicable categories and policy basis. This does not delete or anonymise data.'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.request_type != DataRightsRequest.CORRECTION:
            self.fields.pop('correction_outcome')
        if self.instance.request_type != DataRightsRequest.ERASURE:
            self.fields.pop('erasure_review_completed')
            self.fields.pop('erasure_review_notes')

    def clean_response_summary(self):
        value = (self.cleaned_data.get('response_summary') or '').strip()
        if len(value) > 2000:
            raise forms.ValidationError('Keep the response under 2,000 characters.')
        return value

    def clean_internal_notes(self):
        value = (self.cleaned_data.get('internal_notes') or '').strip()
        if len(value) > 2000:
            raise forms.ValidationError('Keep the notes under 2,000 characters.')
        return value

    def clean_erasure_review_notes(self):
        value = (self.cleaned_data.get('erasure_review_notes') or '').strip()
        if len(value) > 4000:
            raise forms.ValidationError('Keep the retention review notes under 4,000 characters.')
        return value

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get('status')
        if status in (DataRightsRequest.FULFILLED, DataRightsRequest.DECLINED):
            if not (cleaned.get('response_summary') or '').strip():
                self.add_error('response_summary', 'Add a response before closing a request.')
            if cleaned.get('identity_status') != DataRightsRequest.VERIFIED:
                self.add_error('identity_status', "Verify the requester's identity before closing a request.")
        if self.instance.request_type == DataRightsRequest.CORRECTION:
            outcome = cleaned.get('correction_outcome')
            if status == DataRightsRequest.FULFILLED and outcome not in (
                    DataRightsRequest.CORRECTION_APPLIED,
                    DataRightsRequest.CORRECTION_ALREADY_CORRECT):
                self.add_error(
                    'correction_outcome',
                    'Record whether the correction was applied or the existing record was correct.',
                )
            elif status == DataRightsRequest.DECLINED and outcome != DataRightsRequest.CORRECTION_NOT_APPLIED:
                self.add_error('correction_outcome', 'Record that the requested correction was not applied.')
            elif status not in (DataRightsRequest.FULFILLED, DataRightsRequest.DECLINED) and outcome:
                self.add_error(
                    'correction_outcome',
                    'Record a correction outcome when completing or declining the request.',
                )
        if self.instance.request_type == DataRightsRequest.ERASURE:
            review_completed = cleaned.get('erasure_review_completed')
            review_notes = (cleaned.get('erasure_review_notes') or '').strip()
            if review_completed and not review_notes:
                self.add_error('erasure_review_notes', 'Record the retention basis before marking the review complete.')
            if status in (DataRightsRequest.FULFILLED, DataRightsRequest.DECLINED):
                if not review_completed:
                    self.add_error(
                        'erasure_review_completed',
                        'Complete the retention review before closing an erasure request.',
                    )
                if not review_notes:
                    self.add_error(
                        'erasure_review_notes',
                        'Record the retention basis before closing an erasure request.',
                    )
        return cleaned


class PrivacyNoticeForm(RequestFormBase):
    class Meta:
        model = CollegePrivacyNotice
        fields = ['contact_name', 'contact_email', 'contact_phone', 'notice_text']
        widgets = {
            'notice_text': forms.Textarea(attrs={'rows': 16, 'maxlength': 10000}),
        }
        labels = {
            'contact_name': 'Privacy contact name',
            'contact_email': 'Privacy contact email',
            'contact_phone': 'Privacy contact phone',
            'notice_text': 'College-approved privacy notice',
        }
        help_texts = {
            'notice_text': 'Plain text only. Saving publishes it on this college’s public privacy notice page.',
        }
