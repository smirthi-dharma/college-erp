from django.conf import settings
from django.db import models
from django.utils import timezone


class DataRightsRequest(models.Model):
    ACCESS, CORRECTION, ERASURE, GRIEVANCE = 'access', 'correction', 'erasure', 'grievance'
    REQUEST_TYPES = [
        (ACCESS, 'Access my information'),
        (CORRECTION, 'Correct or update my information'),
        (ERASURE, 'Request erasure'),
        (GRIEVANCE, 'Raise a privacy grievance'),
    ]
    CORRECTION_APPLIED, CORRECTION_ALREADY_CORRECT, CORRECTION_NOT_APPLIED = (
        'applied', 'already_correct', 'not_applied')
    CORRECTION_OUTCOMES = [
        (CORRECTION_APPLIED, 'Correction applied'),
        (CORRECTION_ALREADY_CORRECT, 'Existing record is correct'),
        (CORRECTION_NOT_APPLIED, 'Correction not applied'),
    ]

    RECEIVED, IDENTITY_CHECK, IN_REVIEW, AWAITING_INFO, FULFILLED, DECLINED = (
        'received', 'identity_check', 'in_review', 'awaiting_info', 'fulfilled', 'declined')
    STATUSES = [
        (RECEIVED, 'Received'),
        (IDENTITY_CHECK, 'Checking identity'),
        (IN_REVIEW, 'In review'),
        (AWAITING_INFO, 'Waiting for information'),
        (FULFILLED, 'Completed'),
        (DECLINED, 'Declined'),
    ]

    PENDING, VERIFIED, INSUFFICIENT = 'pending', 'verified', 'insufficient'
    IDENTITY_STATUSES = [
        (PENDING, 'Pending'),
        (VERIFIED, 'Verified'),
        (INSUFFICIENT, 'More information required'),
    ]

    PORTAL, EMAIL, PHONE, IN_PERSON, ADMIN_ENTERED = (
        'student_portal', 'email', 'phone', 'in_person', 'admin_entered')
    INTAKE_CHANNELS = [
        (PORTAL, 'Student portal'),
        (EMAIL, 'Email'),
        (PHONE, 'Phone'),
        (IN_PERSON, 'In person'),
        (ADMIN_ENTERED, 'Entered by college admin'),
    ]

    request_type = models.CharField(max_length=12, choices=REQUEST_TYPES)
    # The links are nullable so a college can retain the case record if the subject's
    # account is later removed. Forms require exactly one subject when creating a case.
    student = models.ForeignKey(
        'main_app.Student', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='data_rights_requests')
    guardian = models.ForeignKey(
        'main_app.Guardian', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='data_rights_requests')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='data_rights_requests_created')
    intake_channel = models.CharField(max_length=20, choices=INTAKE_CHANNELS, default=ADMIN_ENTERED)
    identity_status = models.CharField(max_length=12, choices=IDENTITY_STATUSES, default=PENDING)
    status = models.CharField(max_length=20, choices=STATUSES, default=RECEIVED, db_index=True)
    request_details = models.TextField(blank=True, default='')
    correction_outcome = models.CharField(
        max_length=20, choices=CORRECTION_OUTCOMES, blank=True, default='')
    erasure_review_completed = models.BooleanField(default=False)
    erasure_review_notes = models.TextField(blank=True, default='')
    response_summary = models.TextField(blank=True, default='')
    internal_notes = models.TextField(blank=True, default='')
    submitted_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-submitted_at', '-pk']

    def __str__(self):
        return 'Privacy request #%s' % self.pk

    @property
    def subject_label(self):
        if self.student_id:
            student = self.student
            return 'Student %s' % (student.roll_number or student.pk)
        if self.guardian_id:
            return 'Guardian %s' % self.guardian.full_name
        return 'Subject record unavailable'

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.student_id and self.guardian_id:
            raise ValidationError('A request cannot be linked to both a student and a guardian.')
        if self.pk is None and not (self.student_id or self.guardian_id):
            raise ValidationError('A new request must be linked to a student or guardian.')


class ExportLogImmutable(Exception):
    pass


class DataRightsExportLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ExportLogImmutable('Data export log entries cannot be modified.')

    def delete(self):
        raise ExportLogImmutable('Data export log entries cannot be deleted.')

    def bulk_update(self, *args, **kwargs):
        raise ExportLogImmutable('Data export log entries cannot be modified.')

    def bulk_create(self, *args, **kwargs):
        raise ExportLogImmutable('Data export log entries must be created individually.')


class DataRightsExportLog(models.Model):
    """Metadata-only record of an export; the personal-data file is generated and discarded in memory."""
    request = models.ForeignKey(
        DataRightsRequest, on_delete=models.PROTECT, related_name='export_logs')
    exported_by_id = models.BigIntegerField(null=True, blank=True)
    exported_by_email = models.EmailField(blank=True, default='')
    exported_by_role = models.CharField(max_length=1, blank=True, default='')
    student_id = models.PositiveBigIntegerField(db_index=True)
    content_digest = models.CharField(max_length=64)
    scope_version = models.CharField(max_length=32, default='student-v1')
    generated_at = models.DateTimeField(default=timezone.now, db_index=True)

    objects = DataRightsExportLogQuerySet.as_manager()
    audit_exempt = True  # this is itself a durable access log, like StudentAccessLog

    class Meta:
        ordering = ['-generated_at', '-pk']

    def __str__(self):
        return 'Data export for request #%s' % self.request_id

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ExportLogImmutable('Data export log entries cannot be modified.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ExportLogImmutable('Data export log entries cannot be deleted.')


class CollegePrivacyNotice(models.Model):
    """College-approved public privacy text and contact details for this tenant."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    contact_name = models.CharField(max_length=120, blank=True, default='')
    contact_email = models.EmailField(blank=True, default='')
    contact_phone = models.CharField(max_length=40, blank=True, default='')
    notice_text = models.TextField(blank=True, default='', max_length=10000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'college privacy notice'
        verbose_name_plural = 'college privacy notice'

    def __str__(self):
        return 'College privacy notice'
