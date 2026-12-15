import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from main_app.models import CustomUser, Student

from .models import AdmissionApplication, ApplicationDocument

ALLOWED_TRANSITIONS = {
    AdmissionApplication.SUBMITTED: (AdmissionApplication.UNDER_REVIEW, AdmissionApplication.WITHDRAWN),
    AdmissionApplication.UNDER_REVIEW: (
        AdmissionApplication.OFFERED, AdmissionApplication.WAITLISTED, AdmissionApplication.REJECTED,
        AdmissionApplication.WITHDRAWN,
    ),
    AdmissionApplication.OFFERED: (
        AdmissionApplication.ACCEPTED, AdmissionApplication.WAITLISTED, AdmissionApplication.REJECTED,
        AdmissionApplication.WITHDRAWN,
    ),
    AdmissionApplication.WAITLISTED: (
        AdmissionApplication.OFFERED, AdmissionApplication.REJECTED, AdmissionApplication.WITHDRAWN,
    ),
    AdmissionApplication.ACCEPTED: (AdmissionApplication.WITHDRAWN,),
}


class AdmissionWorkflowError(Exception):
    """A requested admission workflow step is not valid for the current record."""


@transaction.atomic
def transition_application(application, new_status):
    locked = AdmissionApplication.objects.select_for_update().get(pk=application.pk)
    allowed = ALLOWED_TRANSITIONS.get(locked.status, ())
    if new_status not in allowed:
        raise AdmissionWorkflowError('That status change is not available from the current stage.')
    locked.status = new_status
    locked.save(update_fields=['status', 'updated_at'])
    application.status = locked.status


@transaction.atomic
def review_document(document, status, note, user):
    document = ApplicationDocument.objects.select_for_update().get(pk=document.pk)
    if document.review_status != ApplicationDocument.PENDING:
        raise AdmissionWorkflowError('This document was already reviewed. Upload a replacement as a new document.')
    if status not in (ApplicationDocument.VERIFIED, ApplicationDocument.REJECTED):
        raise AdmissionWorkflowError('Choose a document review status.')
    note = (note or '').strip()
    if status == ApplicationDocument.REJECTED and not note:
        raise AdmissionWorkflowError('Explain what needs to be replaced.')
    document.review_status = status
    document.review_note = note[:300]
    document.reviewed_by = user
    document.reviewed_at = timezone.now()
    document.save(update_fields=['review_status', 'review_note', 'reviewed_by', 'reviewed_at'])


@transaction.atomic
def enroll_application(application, section, roll_number):
    application = AdmissionApplication.objects.select_for_update().select_related('cycle').get(pk=application.pk)
    if application.status != AdmissionApplication.ACCEPTED:
        raise AdmissionWorkflowError('The applicant must accept an offer before enrollment.')
    if application.enrolled_student_id:
        raise AdmissionWorkflowError('This application is already linked to a student.')
    if section.batch.programme_id != application.cycle.programme_id:
        raise AdmissionWorkflowError('The selected section belongs to a different programme.')
    if CustomUser.objects.filter(email__iexact=application.email).exists():
        raise ValidationError('An account already uses this applicant email.')
    if Student.objects.filter(roll_number__iexact=roll_number).exists():
        raise ValidationError('This roll number is already assigned to a student.')

    user = CustomUser.objects.create_user(
        email=application.email,
        # A random, undisclosed credential lets the existing password-reset flow issue a setup link.
        password=secrets.token_urlsafe(48),
        user_type=CustomUser.STUDENT,
        first_name=application.first_name,
        last_name=application.last_name,
        gender=application.gender,
        address=application.address,
        phone=application.phone,
    )
    student = Student.objects.get(admin=user)
    student.section = section
    student.roll_number = roll_number
    student.date_of_birth = application.date_of_birth
    student.save()

    application.status = AdmissionApplication.ENROLLED
    application.enrolled_student = student
    application.save(update_fields=['status', 'enrolled_student', 'updated_at'])
    return student
