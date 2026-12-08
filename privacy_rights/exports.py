"""Create bounded, in-memory data packages for verified student access requests."""
import hashlib
import json
import math

from django.utils import timezone

from academics.models import Enrolment
from main_app.models import AttendanceReport, Student, StudentGuardian, StudentResult

EXPORT_SCOPE_VERSION = 'student-v1'


def _iso(value):
    return value.isoformat() if value is not None else None


def _number(value):
    return float(value) if math.isfinite(value) else None


def build_student_export(student):
    """Return UTF-8 JSON bytes and their digest for one student's approved export scope.

    Guardian contact data, media files, message-delivery content, audit records, and other students' data
    are intentionally excluded from this first scope.
    """
    student = Student.objects.select_related(
        'admin', 'section__batch__programme__department', 'section__batch__regulation__programme'
    ).get(pk=student.pk)
    user = student.admin
    section = student.section

    guardian_relationships = [
        {'relationship': link.get_relation_display(), 'is_primary': link.is_primary}
        for link in StudentGuardian.objects.filter(student=student).order_by('pk')
    ]
    enrolments = Enrolment.objects.filter(student=student).select_related(
        'offering__subject', 'offering__term', 'offering__section__batch__programme',
        'offering__section__batch__regulation'
    ).order_by('offering__term__start_date', 'offering__subject__code', 'pk')
    attendance = AttendanceReport.objects.filter(student=student).select_related(
        'attendance__offering__subject'
    ).order_by('attendance__date', 'attendance__period', 'pk')
    results = StudentResult.objects.filter(student=student).select_related(
        'offering__subject', 'offering__term'
    ).order_by('offering__term__start_date', 'offering__subject__code', 'pk')

    current_placement = None
    if section:
        batch = section.batch
        current_placement = {
            'section': section.name,
            'programme': batch.programme.name,
            'programme_code': batch.programme.code,
            'batch_start_year': batch.start_year,
            'regulation': batch.regulation.name,
        }

    package = {
        'format': 'college-erp-student-data-export',
        'scope_version': EXPORT_SCOPE_VERSION,
        'generated_at': timezone.now().isoformat(),
        'student': {
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
            'phone': user.phone,
            'gender': user.gender,
            'address': user.address,
            'account_created_at': _iso(user.date_joined),
            'account_active': user.is_active,
            'roll_number': student.roll_number,
            'date_of_birth': _iso(student.date_of_birth),
            'current_placement': current_placement,
        },
        'guardian_relationships': guardian_relationships,
        'enrolments': [
            {
                'subject_code': row.offering.subject.code,
                'subject_name': row.offering.subject.name,
                'semester': row.offering.subject.semester,
                'credits': str(row.offering.subject.credits),
                'term': row.offering.term.name,
                'section': row.offering.section.name,
                'programme': row.offering.section.batch.programme.name,
                'status': row.get_status_display(),
                'source': row.get_source_display(),
                'enrolled_on': _iso(row.enrolled_on),
                'withdrawn_on': _iso(row.withdrawn_on),
            }
            for row in enrolments
        ],
        'attendance': [
            {
                'date': _iso(row.attendance.date),
                'period': row.attendance.period,
                'subject_code': row.attendance.offering.subject.code,
                'subject_name': row.attendance.offering.subject.name,
                'status': row.get_status_display(),
                'needs_review': row.needs_review,
            }
            for row in attendance
        ],
        'internal_marks': [
            {
                'term': row.offering.term.name,
                'subject_code': row.offering.subject.code,
                'subject_name': row.offering.subject.name,
                'test': _number(row.test),
                'exam': _number(row.exam),
            }
            for row in results
        ],
        'scope_notes': {
            'included': [
                'Student account and profile fields',
                'Current academic placement and enrolment history',
                'Attendance records and internal marks',
                'Guardian relationship labels without guardian contact details',
            ],
            'excluded': [
                'Guardian names, phone numbers, email addresses, and consent evidence',
                'Profile-photo and consent-scan file contents',
                'Message delivery content and audit-log entries',
                'Records belonging to another student',
            ],
        },
    }
    content = json.dumps(package, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
    return content, hashlib.sha256(content).hexdigest()
