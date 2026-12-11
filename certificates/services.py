"""Issuing, cancelling and checking certificates (docs/CERTIFICATES_ACCEPTANCE.md)."""
import math
import secrets

from django.db import transaction
from django.utils import timezone

from .models import Certificate, CertificateCounter

CODE_LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # pragma: allowlist secret (an alphabet: no 0/O or 1/I/L, so codes read aloud without mistakes)
PURPOSES = [('bank loan', 'Bank loan'), ('scholarship', 'Scholarship'), ('passport', 'Passport'),
            ('bus / rail concession', 'Bus / rail concession'), ('internship', 'Internship'), ('other', 'Other (type it)')]
LEAVING_REASONS = [('Course completed', 'Course completed'), ('Discontinued', 'Discontinued'),
                   ('Transfer to another institution', 'Transfer to another institution'), ('other', 'Other (type it)')]
ERASED = 'Erased'


class CertificateError(Exception):
    pass


def academic_year(day):
    first = day.year if day.month >= 7 else day.year - 1
    return '%d-%02d' % (first, (first + 1) % 100)


def ordinal(n):
    return '%d%s' % (n, 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th'))


def year_of_study(batch, day):
    """Academic years since the batch started, plus 1, never above the programme's length (C6)."""
    first = day.year if day.month >= 7 else day.year - 1
    years = math.ceil(batch.programme.duration_semesters / 2)
    return max(1, min(first - batch.start_year + 1, years))


def primary_parent(student):
    from main_app.models import StudentGuardian
    link = StudentGuardian.objects.filter(student=student, is_primary=True).select_related('guardian').order_by('pk').first()
    return link.guardian.full_name if link else ''


def _student_fields(student, day):
    student = type(student).objects.select_related('admin', 'section__batch__programme').get(pk=student.pk)
    if not student.section_id:
        raise CertificateError('This student has no section, so the ERP cannot say what they study. Put them in a section first.')
    batch = student.section.batch
    user = student.admin
    return student, {
        'name': ('%s %s' % (user.first_name, user.last_name)).strip(),
        'roll_number': student.roll_number or '',
        'gender': user.gender or '',
        'parent': primary_parent(student),
        'programme': batch.programme.name,
        'programme_code': batch.programme.code,
        'batch': batch.start_year,
        'year_of_study': ordinal(year_of_study(batch, day)),
        'academic_year': academic_year(day),
    }


def _relation(fields):
    if not fields['parent'] or fields['gender'] not in ('M', 'F'):
        return ''
    return ', %s of %s,' % ('son' if fields['gender'] == 'M' else 'daughter', fields['parent'])


def bonafide_text(f):
    roll = ' (roll no. %s)' % f['roll_number'] if f['roll_number'] else ''
    return ('This is to certify that %s%s%s is a bonafide student of this college, studying in the %s year of %s (batch %s) '
            'during the academic year %s. This certificate is issued on request for the purpose of %s.'
            % (f['name'], roll, _relation(f), f['year_of_study'], f['programme'], f['batch'], f['academic_year'], f['purpose']))


def tc_text(f):
    roll = ' (roll no. %s)' % f['roll_number'] if f['roll_number'] else ''
    return ('This is to certify that %s%s%s was a student of this college in %s, admitted with the batch of %s, and left on %s '
            'while in the %s year. Reason for leaving: %s. Conduct and character: %s.%s'
            % (f['name'], roll, _relation(f), f['programme'], f['batch'], f['date_of_leaving'], f['year_of_study'],
               f['reason'], f['conduct'], (' Remarks: %s.' % f['remarks'].rstrip('.')) if f['remarks'] else ''))


def _new_code():
    while True:
        code = ''.join(secrets.choice(CODE_LETTERS) for _ in range(12))
        if not Certificate.objects.filter(code=code).exists():
            return code


def _issue(kind, student, fields, text, user, day):
    counter, _ = CertificateCounter.objects.select_for_update().get_or_create(kind=kind, academic_year=fields['academic_year'])
    counter.last += 1
    counter.save()
    return Certificate.objects.create(kind=kind, academic_year=fields['academic_year'], number=counter.last, student=student,
                                      code=_new_code(), fields=fields, text=text, issued_on=day, issued_by=user)


@transaction.atomic
def issue_bonafide(student, purpose, user, day=None):
    day = day or timezone.localdate()
    purpose = ' '.join((purpose or '').split())
    if not purpose:
        raise CertificateError('Say what the certificate is for.')
    student, fields = _student_fields(student, day)
    fields['purpose'] = purpose[:100]
    return _issue(Certificate.BONAFIDE, student, fields, bonafide_text(fields), user, day)


def tc_warnings(student):
    """Fees still due and classes still enrolled in (C9): shown before a TC is issued, never a block."""
    from academics.models import Enrolment
    from fees import services as fees
    due = sum(d.total_due for d in fees.dues_for(student))
    return {'due': due, 'classes': Enrolment.objects.filter(student=student, status=Enrolment.ACTIVE).count()}


@transaction.atomic
def issue_tc(student, user, date_of_leaving, reason, conduct='Good', remarks='', day=None):
    day = day or timezone.localdate()
    from main_app.models import Student
    Student.objects.select_for_update().get(pk=student.pk)  # two clerks at once still make one TC
    if Certificate.objects.filter(student=student, kind=Certificate.TC, status=Certificate.VALID).exists():
        raise CertificateError('This student already has a transfer certificate. Cancel it first to issue a new one.')
    reason, conduct = ' '.join((reason or '').split()), ' '.join((conduct or '').split())
    if not reason or not conduct:
        raise CertificateError('Give the reason for leaving and the conduct.')
    student, fields = _student_fields(student, day)
    fields.update({'date_of_leaving': date_of_leaving.strftime('%d %b %Y'), 'reason': reason[:120], 'conduct': conduct[:60],
                   'remarks': ' '.join((remarks or '').split())[:200]})
    return _issue(Certificate.TC, student, fields, tc_text(fields), user, day)


@transaction.atomic
def cancel(certificate, reason, user):
    certificate = Certificate.objects.select_for_update().get(pk=certificate.pk)
    reason = ' '.join((reason or '').split())
    if certificate.cancelled:
        raise CertificateError('This certificate is already cancelled.')
    if not 5 <= len(reason) <= 300:
        raise CertificateError('Give a reason of 5 to 300 characters.')
    certificate.status, certificate.cancel_reason = Certificate.CANCELLED, reason
    certificate.cancelled_by, certificate.cancelled_at = user, timezone.now()
    certificate.save()
    return certificate


def erase_student(student):
    """DPDP erasure (C14): the register keeps the certificates, the frozen name and parent become "Erased"."""
    for certificate in Certificate.objects.filter(student=student):
        old = certificate.fields
        for key in ('name', 'parent'):
            if old.get(key):
                certificate.text = certificate.text.replace(old[key], ERASED)
                old[key] = ERASED
        certificate.fields = dict(old, roll_number='')
        if old.get('roll_number'):
            certificate.text = certificate.text.replace(' (roll no. %s)' % old['roll_number'], '')
        certificate.save()
