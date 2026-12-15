import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


def admission_document_path(instance, filename):
    """Store documents under unguessable tenant-private names, never applicant filenames."""
    extension = os.path.splitext(filename)[1].lower()
    return f'admissions/{uuid.uuid4().hex}{extension}'


class AdmissionCycle(models.Model):
    programme = models.ForeignKey('academics.Programme', on_delete=models.PROTECT, related_name='admission_cycles')
    name = models.CharField(max_length=40, help_text='For example, 2027–28 intake')
    opens_on = models.DateField()
    closes_on = models.DateField()
    is_open = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='admission_cycles_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-opens_on', 'programme__code', 'name']
        constraints = [models.UniqueConstraint(fields=['programme', 'name'], name='admission_cycle_programme_name_uniq')]

    def __str__(self):
        return f'{self.programme.code} · {self.name}'

    def clean(self):
        if self.opens_on and self.closes_on and self.closes_on < self.opens_on:
            raise ValidationError({'closes_on': 'The closing date must be on or after the opening date.'})

    @property
    def accepting_applications(self):
        return self.intake_state == 'Open'

    @property
    def intake_state(self):
        if not self.is_open:
            return 'Paused'
        today = timezone.localdate()
        if today < self.opens_on:
            return 'Scheduled'
        if today > self.closes_on:
            return 'Closed'
        return 'Open'


class AdmissionApplication(models.Model):
    SUBMITTED = 'submitted'
    UNDER_REVIEW = 'under_review'
    OFFERED = 'offered'
    WAITLISTED = 'waitlisted'
    REJECTED = 'rejected'
    ACCEPTED = 'accepted'
    ENROLLED = 'enrolled'
    WITHDRAWN = 'withdrawn'
    STATUS_CHOICES = [
        (SUBMITTED, 'Submitted'),
        (UNDER_REVIEW, 'Under review'),
        (OFFERED, 'Offer made'),
        (WAITLISTED, 'Waitlisted'),
        (REJECTED, 'Not admitted'),
        (ACCEPTED, 'Offer accepted'),
        (ENROLLED, 'Enrolled'),
        (WITHDRAWN, 'Withdrawn'),
    ]
    GENDER_CHOICES = [('M', 'Male'), ('F', 'Female')]

    cycle = models.ForeignKey(AdmissionCycle, on_delete=models.PROTECT, related_name='applications')
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=13)
    date_of_birth = models.DateField()
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    address = models.TextField()
    previous_qualification = models.CharField(max_length=120, blank=True, default='')
    previous_institution = models.CharField(max_length=150, blank=True, default='')
    previous_result = models.CharField(max_length=50, blank=True, default='', help_text='Record the grade or scale used by the applicant.')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=SUBMITTED, db_index=True)
    review_notes = models.TextField(blank=True, default='')
    enrolled_student = models.OneToOneField(
        'main_app.Student', null=True, blank=True, on_delete=models.SET_NULL, related_name='admission_application')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='admission_applications_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(Lower('email'), 'cycle', name='admission_application_cycle_email_uniq'),
        ]

    def __str__(self):
        return f'{self.application_number} · {self.applicant_name}'

    @property
    def application_number(self):
        year = timezone.localtime(self.created_at).year if self.created_at else timezone.localdate().year
        return f'ADM-{year}-{self.pk:06d}' if self.pk else 'Pending'

    @property
    def applicant_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    def clean(self):
        if self.email:
            self.email = self.email.strip().lower()
        if self.cycle_id and self.enrolled_student_id:
            student_email = self.enrolled_student.admin.email.casefold()
            if student_email != self.email.casefold():
                raise ValidationError({'enrolled_student': 'The linked student must use the applicant email address.'})


class ApplicationDocument(models.Model):
    IDENTITY = 'identity'
    BIRTH_CERTIFICATE = 'birth_certificate'
    SCHOOL_MARKSHEET = 'school_marksheet'
    TRANSFER_CERTIFICATE = 'transfer_certificate'
    COMMUNITY_CERTIFICATE = 'community_certificate'
    OTHER = 'other'
    DOCUMENT_TYPES = [
        (IDENTITY, 'Identity proof'),
        (BIRTH_CERTIFICATE, 'Birth certificate'),
        (SCHOOL_MARKSHEET, 'School marksheet'),
        (TRANSFER_CERTIFICATE, 'Transfer certificate'),
        (COMMUNITY_CERTIFICATE, 'Community certificate'),
        (OTHER, 'Other document'),
    ]
    PENDING, VERIFIED, REJECTED = 'pending', 'verified', 'rejected'
    REVIEW_STATUSES = [(PENDING, 'Pending review'), (VERIFIED, 'Verified'), (REJECTED, 'Needs replacement')]

    application = models.ForeignKey(AdmissionApplication, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(max_length=24, choices=DOCUMENT_TYPES)
    file = models.FileField(upload_to=admission_document_path)
    review_status = models.CharField(max_length=10, choices=REVIEW_STATUSES, default=PENDING)
    review_note = models.CharField(max_length=300, blank=True, default='')
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='admission_documents_uploaded')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='admission_documents_reviewed')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['document_type', '-created_at', '-pk']

    def __str__(self):
        return f'{self.get_document_type_display()} for {self.application.application_number}'
