"""DPDP Act rights: a copy of a student's data, erasure by anonymisation, requests (docs/DPDP_ACCEPTANCE.md, P6-P10)."""
import io

from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook

from bulk_import.services import safe_cell

from .models import DataRequest, Erasure

MAX_OPEN_PER_STUDENT = 5
RECIPIENTS = [
    ('Meta Platforms (WhatsApp Cloud API)', "Parent's name, phone number and the message text (absence and fee alerts)",
     'Only for parents who said yes to WhatsApp messages'),
    ('Razorpay', 'Name, e-mail, phone, amount and receipt reference of online fee payments',
     'Only when fees are paid online'),
    ('Our hosting and backups (servers in India)', 'All of the personal data listed here', 'To run the college ERP for the college'),
]
ERASED = '(erased)'


def rupees(paise):
    return '%.2f' % (paise / 100)


def number(value):
    """A number cell (never a formula-looking string): 11.0 shows as 11, 1000.5 as 1000.5."""
    return None if value is None else (int(value) if float(value) == int(value) else float(value))


def _sheet(book, title, header, rows):
    ws = book.create_sheet(title)
    ws.append(header)
    for row in rows:
        ws.append([safe_cell(v) if isinstance(v, str) else v for v in row])
    return ws


def _guardian_links(student):
    from main_app.models import StudentGuardian
    return list(StudentGuardian.objects.filter(student=student).select_related('guardian').order_by('-is_primary', 'pk'))


def messages_about(student, links=None):
    """WhatsApp messages sent to this student's parents that name them (a message to a shared parent may name a sibling)."""
    from messaging.models import DigestMessage
    links = _guardian_links(student) if links is None else links
    first = (student.admin.first_name or '').strip()
    if not links or not first:
        return DigestMessage.objects.none()
    return (DigestMessage.objects.filter(guardian_id__in=[link.guardian_id for link in links], rendered_text__icontains=first)
            .order_by('digest_date', 'pk'))


def export_workbook(student):
    """Every record about one student (P6), as an .xlsx file in bytes. The caller writes the audit entry."""
    from academics.models import Enrolment
    from fees.models import LedgerEntry, Receipt
    from main_app.models import AttendanceReport, ConsentRecord, StudentResult
    from obe.models import Mark
    from student360.models import StudentAccessLog

    user = student.admin
    links = _guardian_links(student)
    book = Workbook()
    about = book.active
    about.title = 'About'
    for row in (['Copy of your personal data (DPDP Act, 2023, section 11)'], [],
                ['Prepared on', timezone.localtime().strftime('%d %b %Y %H:%M')],
                ['Each sheet holds one kind of record. If something is wrong, ask the college to correct it.'], [],
                ['Who else receives some of this data', 'What', 'When']):
        about.append(row)
    for row in RECIPIENTS:
        about.append(list(row))

    section = student.section
    _sheet(book, 'Profile', ['Field', 'Value'], [
        ('First name', user.first_name), ('Last name', user.last_name), ('E-mail', user.email), ('Phone', user.phone),
        ('Gender', user.get_gender_display() if user.gender else ''), ('Address', user.address),
        ('Roll number', student.roll_number or ''), ('Date of birth', student.date_of_birth.isoformat() if student.date_of_birth else ''),
        ('Programme', str(section.batch.programme) if section else ''), ('Batch', str(section.batch) if section else ''),
        ('Section', section.name if section else ''), ('Photo on file', 'yes' if user.profile_pic else 'no'),
        ('Account created', timezone.localtime(user.created_at).strftime('%d %b %Y'))])
    _sheet(book, 'Parents', ['Name', 'Relation', 'Primary contact', 'Phone', 'E-mail', 'WhatsApp consent', 'Language'],
           [(g.guardian.full_name, g.get_relation_display(), 'yes' if g.is_primary else 'no', g.guardian.phone, g.guardian.email,
             g.guardian.get_whatsapp_consent_display(), g.guardian.get_preferred_language_display()) for g in links])
    names = {g.guardian_id: g.guardian.full_name for g in links}
    _sheet(book, 'Consent', ['Parent', 'Answer', 'How', 'Note', 'Recorded on', 'Recorded by (role)'],
           [(names.get(c.guardian_id, ''), c.value, c.get_method_display(), c.note,
             timezone.localtime(c.recorded_at).strftime('%d %b %Y %H:%M'), c.recorded_by_role or 'system')
            for c in ConsentRecord.objects.filter(guardian_id__in=names).order_by('recorded_at', 'pk')])
    _sheet(book, 'Classes', ['Subject code', 'Subject', 'Section', 'Term', 'Status', 'From', 'Until'],
           [(e.offering.subject.code, e.offering.subject.name, str(e.offering.section), str(e.offering.term), e.get_status_display(),
             e.enrolled_on.isoformat(), e.withdrawn_on.isoformat() if e.withdrawn_on else '')
            for e in Enrolment.objects.filter(student=student).select_related(
                'offering__subject', 'offering__section__batch__programme', 'offering__term').order_by('pk')])
    _sheet(book, 'Attendance', ['Date', 'Subject', 'Status'],
           [(r.attendance.date.isoformat(), r.attendance.offering.subject.code, r.get_status_display())
            for r in AttendanceReport.objects.filter(student=student).select_related('attendance__offering__subject')
            .order_by('attendance__date', 'pk')])
    marks = [(r.offering.subject.code, 'Test / exam (old marks page)', '', number(r.test), number(r.exam))
             for r in StudentResult.objects.filter(student=student).select_related('offering__subject').order_by('pk')]
    marks += [(m.question.assessment.offering.subject.code, m.question.assessment.name, m.question.label,
               'AB' if m.absent else number(m.marks), number(m.question.max_marks))
              for m in Mark.objects.filter(student=student).select_related('question__assessment__offering__subject')
              .order_by('question__assessment_id', 'question__order', 'question_id')]
    _sheet(book, 'Marks', ['Subject code', 'Assessment', 'Question', 'Marks', 'Out of / exam'], marks)
    _sheet(book, 'Fees', ['Date', 'What', 'Fee head', 'Amount (Rs)', 'Note'],
           [(e.on_date.isoformat(), e.get_kind_display(), e.head.name if e.head_id else '', number(e.amount / 100), e.note)
            for e in LedgerEntry.objects.filter(student=student).select_related('head').order_by('on_date', 'pk')])
    _sheet(book, 'Receipts', ['Receipt', 'Date', 'Mode', 'Amount (Rs)', 'Status'],
           [(r.display_number, r.paid_on.isoformat(), r.get_mode_display(), number(r.amount / 100), r.get_status_display())
            for r in Receipt.objects.filter(student=student).order_by('paid_on', 'pk')])
    _sheet(book, 'WhatsApp messages', ['Date', 'Kind', 'To', 'Status', 'Text'],
           [(m.digest_date.isoformat(), m.get_kind_display(), names.get(m.guardian_id, ''), m.get_status_display(), m.rendered_text)
            for m in messages_about(student, links)])
    _sheet(book, 'Privacy requests', ['Received', 'Kind', 'Status', 'Answer by', 'Answer'],
           [(r.received_on.isoformat(), r.get_kind_display(), r.get_status_display(), r.due_on.isoformat(), r.resolution)
            for r in DataRequest.objects.filter(student=student).order_by('received_on', 'pk')])
    from main_app.models import CustomUser
    roles = dict(CustomUser.USER_TYPE)
    _sheet(book, 'Who opened your record', ['When', 'Role', 'Result'],
           [(timezone.localtime(a.timestamp).strftime('%d %b %Y %H:%M'), roles.get(a.viewer_role, a.viewer_role), a.get_outcome_display())
            for a in StudentAccessLog.objects.filter(student_id=student.pk).order_by('timestamp', 'pk')])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def export_filename(student):
    return 'my-data-%s.xlsx' % (student.roll_number or student.pk)


# --- requests --------------------------------------------------------------------------------------------------------

def open_count(student):
    return DataRequest.objects.filter(student=student, status__in=DataRequest.OPEN).count()


def close(request_obj, user, status, resolution):
    request_obj.status, request_obj.resolution = status, resolution
    request_obj.handled_by = user
    request_obj.closed_at = None if status in DataRequest.OPEN else timezone.now()
    request_obj.save()


# --- erasure ---------------------------------------------------------------------------------------------------------

def blockers(student):
    """Why this student's data cannot be erased yet (P8, P10); empty when it can."""
    from academics.models import Enrolment
    from fees import services as fees
    reasons = []
    if Erasure.objects.filter(student=student).exists():
        return ["This student's data has already been erased."]
    active = Enrolment.objects.filter(student=student, status=Enrolment.ACTIVE).count()
    if active:
        reasons.append('Still enrolled in %d class%s: withdraw them first (or wait until they leave).' % (active, '' if active == 1 else 'es'))
    due = fees.total_due(student)
    if due > 0:
        reasons.append('Owes Rs %s in fees.' % rupees(due))
    if fees.pending_clearance(student):
        reasons.append('Has a cheque or demand draft not yet cleared.')
    return reasons


def confirmation_word(student):
    return student.roll_number or student.admin.email


@transaction.atomic
def erase(student, actor, request_obj=None):
    """Anonymise one student (P7, P9). Raises ValueError when blocked. Returns the Erasure record."""
    from main_app.models import Student, StudentGuardian
    from messaging.models import DigestMessage
    student = Student.objects.select_for_update().select_related('admin').get(pk=student.pk)
    problems = blockers(student)
    if problems:
        raise ValueError(' '.join(problems))
    user = student.admin
    links = _guardian_links(student)
    sole, shared = [], []
    for link in links:
        (shared if StudentGuardian.objects.filter(guardian_id=link.guardian_id).exclude(student=student).exists() else sole).append(link)

    cleared_messages = 0
    for message in DigestMessage.objects.filter(guardian_id__in=[link.guardian_id for link in sole]).exclude(rendered_text='', params=[]):
        message.rendered_text, message.params = '', []  # date, kind and delivery status stay
        message.save(update_fields=['rendered_text', 'params', 'updated_at'])
        cleared_messages += 1
    from certificates.services import erase_student as erase_certificates
    erase_certificates(student)  # the register keeps them; the frozen name and parent go
    from messaging.models import MarksNotice
    for notice in MarksNotice.objects.filter(student=student):  # what parents were told about this child's marks
        notice.delete()
    for link in sole:
        guardian = link.guardian
        guardian.full_name, guardian.email = 'Erased parent', ''
        guardian.phone = 'E%012d' % guardian.pk  # unique and never a real number, so nothing can be sent
        guardian.whatsapp_consent, guardian.preferred_language = guardian.CONSENT_NO, ''
        guardian.save()
    for link in shared:
        link.delete()

    if user.profile_pic:
        user.profile_pic.delete(save=False)
    user.first_name, user.last_name = 'Erased', 'student #%d' % student.pk
    user.email = 'erased-%d@erased.invalid' % user.pk
    user.phone = user.address = user.gender = ''
    user.profile_pic = ''
    user.is_active = False
    user.set_unusable_password()
    user.save()
    student.roll_number, student.date_of_birth = None, None
    student.save()

    for kept in DataRequest.objects.filter(student=student):  # the requests are kept as proof they were handled
        kept.requester_name = kept.request_text = ERASED
        if request_obj is not None and kept.pk == request_obj.pk:
            request_obj = kept
        else:
            kept.save()
    summary = {'parents_anonymised': len(sole), 'parents_unlinked': len(shared), 'messages_cleared': cleared_messages}
    erasure = Erasure.objects.create(student=student, request=request_obj, erased_by_email=actor.email, summary=summary)
    if request_obj is not None:
        close(request_obj, actor, DataRequest.COMPLETED,
              (request_obj.resolution + '\n' if request_obj.resolution else '') + 'Personal data erased on %s.' % timezone.localdate().isoformat())
    return erasure
