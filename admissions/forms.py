from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from academics.models import Programme, Section
from bulk_import.parsing import normalize_phone
from main_app.models import CustomUser, Student

from .models import AdmissionApplication, AdmissionCycle, ApplicationDocument
from .services import ALLOWED_TRANSITIONS


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault('class', 'form-check-input')
            else:
                field.widget.attrs.setdefault('class', 'form-control')


class AdmissionCycleForm(StyledModelForm):
    class Meta:
        model = AdmissionCycle
        fields = ['programme', 'name', 'opens_on', 'closes_on', 'is_open']
        widgets = {
            'opens_on': forms.DateInput(attrs={'type': 'date'}),
            'closes_on': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_name(self):
        return self.cleaned_data['name'].strip()

    def clean(self):
        cleaned = super().clean()
        programme = cleaned.get('programme')
        if (self.instance.pk and programme and programme.pk != self.instance.programme_id
                and self.instance.applications.exists()):
            self.add_error('programme', 'A cycle with applications cannot be moved to another programme.')
        return cleaned


class AdmissionApplicationForm(StyledModelForm):
    class Meta:
        model = AdmissionApplication
        fields = [
            'cycle', 'first_name', 'last_name', 'email', 'phone', 'date_of_birth', 'gender', 'address',
            'previous_qualification', 'previous_institution', 'previous_result', 'review_notes',
        ]
        widgets = {'date_of_birth': forms.DateInput(attrs={'type': 'date'}), 'address': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        cycles = AdmissionCycle.objects.filter(is_open=True).select_related('programme')
        if self.instance.pk:
            cycles = cycles | AdmissionCycle.objects.filter(pk=self.instance.cycle_id).select_related('programme')
        self.fields['cycle'].queryset = cycles.distinct()
        self.fields['cycle'].label = 'Admission cycle and programme'
        self.fields['review_notes'].required = False

    def clean_first_name(self):
        return self.cleaned_data['first_name'].strip()

    def clean_last_name(self):
        return self.cleaned_data['last_name'].strip()

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data.get('phone', ''))
        if not phone:
            raise ValidationError('Enter a valid 10-digit Indian mobile number.')
        return phone

    def clean(self):
        cleaned = super().clean()
        cycle, email = cleaned.get('cycle'), cleaned.get('email')
        if cycle and email and AdmissionApplication.objects.filter(cycle=cycle, email__iexact=email).exclude(pk=self.instance.pk).exists():
            self.add_error('email', 'An application with this email already exists in the selected cycle.')
        if cycle and not self.instance.pk and not cycle.is_open:
            self.add_error('cycle', 'This admission cycle is paused.')
        return cleaned


class ApplicationDocumentForm(StyledModelForm):
    MAX_BYTES = 5 * 1024 * 1024
    ALLOWED_IMAGE_FORMATS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}

    class Meta:
        model = ApplicationDocument
        fields = ['document_type', 'file']

    def clean_file(self):
        uploaded = self.cleaned_data['file']
        if uploaded.size > self.MAX_BYTES:
            raise ValidationError('Each document must be 5 MB or smaller.')
        extension = Path(uploaded.name).suffix.lower()
        if extension == '.pdf':
            uploaded.seek(0)
            signature = uploaded.read(5)
            uploaded.seek(0)
            if signature != b'%PDF-':
                raise ValidationError('The selected file is not a valid PDF.')
            return uploaded
        expected_format = self.ALLOWED_IMAGE_FORMATS.get(extension)
        if expected_format is None:
            raise ValidationError('Upload a PDF, JPEG, PNG, or WebP document.')
        try:
            uploaded.seek(0)
            image = Image.open(uploaded)
            image.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValidationError('The selected image could not be verified.') from exc
        finally:
            uploaded.seek(0)
        if image.format != expected_format:
            raise ValidationError('The file contents do not match the selected file type.')
        return uploaded


class ApplicationReviewForm(StyledModelForm):
    class Meta:
        model = AdmissionApplication
        fields = ['review_notes']
        widgets = {'review_notes': forms.Textarea(attrs={'rows': 3})}


class ApplicationTransitionForm(forms.Form):
    status = forms.ChoiceField(widget=forms.HiddenInput)

    def __init__(self, application, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [choice for choice in AdmissionApplication.STATUS_CHOICES
                   if choice[0] in ALLOWED_TRANSITIONS.get(application.status, ())]
        self.fields['status'].choices = choices


class ApplicationDocumentReviewForm(forms.Form):
    review_status = forms.ChoiceField(
        choices=[(ApplicationDocument.VERIFIED, 'Verified'), (ApplicationDocument.REJECTED, 'Needs replacement')],
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    review_note = forms.CharField(
        required=False, max_length=300, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('review_status') == ApplicationDocument.REJECTED and not cleaned.get('review_note', '').strip():
            self.add_error('review_note', 'Add a short note explaining what needs replacement.')
        return cleaned


class AdmissionApplicationFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=120, label='Search', widget=forms.SearchInput(attrs={
        'class': 'form-control', 'placeholder': 'Name, email, phone, or application number',
    }))
    cycle = forms.ModelChoiceField(queryset=AdmissionCycle.objects.none(), required=False, empty_label='All cycles')
    programme = forms.ModelChoiceField(queryset=Programme.objects.none(), required=False, empty_label='All programmes')
    status = forms.ChoiceField(
        choices=[('', 'All statuses'), *AdmissionApplication.STATUS_CHOICES], required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault('class', 'form-control')
        self.fields['cycle'].queryset = AdmissionCycle.objects.select_related('programme')
        self.fields['programme'].queryset = Programme.objects.order_by('name')


class ApplicationEnrollmentForm(forms.Form):
    section = forms.ModelChoiceField(queryset=Section.objects.none(), widget=forms.Select(attrs={'class': 'form-control'}))
    roll_number = forms.CharField(max_length=30, widget=forms.TextInput(attrs={'class': 'form-control'}))

    def __init__(self, application, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.application = application
        self.fields['section'].queryset = Section.objects.filter(
            batch__programme=application.cycle.programme,
        ).select_related('batch__programme').order_by('batch__start_year', 'name')

    def clean_roll_number(self):
        roll_number = self.cleaned_data['roll_number'].strip()
        if not roll_number:
            raise ValidationError('Enter the student roll number.')
        if Student.objects.filter(roll_number__iexact=roll_number).exists():
            raise ValidationError('This roll number is already assigned to a student.')
        return roll_number

    def clean(self):
        cleaned = super().clean()
        section = cleaned.get('section')
        if section and section.batch.programme_id != self.application.cycle.programme_id:
            self.add_error('section', 'Choose a section in the applicant\'s programme.')
        if CustomUser.objects.filter(email__iexact=self.application.email).exists():
            raise ValidationError('An account already uses this email. Resolve the existing record before enrolling.')
        return cleaned
