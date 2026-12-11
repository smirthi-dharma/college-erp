"""Running the WhatsApp messages (absence digest, fee reminders and marks alerts): start a run, send each message once, record what
happened. Runs inside one college.

Never-twice rests on three things: the unique (kind, date, mode) on DigestRun, the unique (kind, guardian, date, mode) on
DigestMessage, and a row lock plus the status `sending` written BEFORE the WhatsApp call. A message whose outcome is
unclear (timeout, a worker that died mid-send) becomes `unknown` and is never retried automatically.
"""
import datetime
import logging

from django.db import connection, transaction
from django.utils import timezone

from colleges.models import MessageRoute
from main_app import whatsapp

from . import digest, texts
from .models import (
    ABSENCE,
    FEES,
    MARKS,
    CollegeSecret,
    DigestMessage,
    DigestRun,
    DigestSettings,
    MarksNotice,
    UsageRate,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
RETRY_DELAYS = (60, 300, 900)  # seconds after attempt 1, 2, 3
BUILD_TIMEOUT = datetime.timedelta(minutes=10)  # a run still "building" after this is resumed
SENDING_TIMEOUT = datetime.timedelta(minutes=10)  # a message still "sending" after this is marked unknown
REQUEUE_AFTER = datetime.timedelta(minutes=30)  # a queued message nobody picked up is handed to a worker again
DEFAULT_CATEGORY = 'utility'  # Meta's category for these templates; the webhook corrects it from Meta's own report
TEMPLATE_KEY = {ABSENCE: 'absence_digest', FEES: 'fee_reminder', MARKS: 'marks_alert'}
TOKEN_SECRET = 'whatsapp_access_token'  # noqa: S105  # pragma: allowlist secret  (the name of the stored secret, not a secret)


# --- credentials -----------------------------------------------------------------------------------------------

def credentials_for(settings):
    """This college's own WhatsApp number and token if both are set, otherwise the platform's (from the environment)."""
    token = CollegeSecret.get(TOKEN_SECRET) if settings.phone_number_id else None
    if settings.phone_number_id and token:
        return whatsapp.Credentials(settings.phone_number_id, token)
    return None  # the sender then uses the platform credentials from the environment


# --- starting a run --------------------------------------------------------------------------------------------

def template_key(message):
    if message.kind == FEES and message.template_name.startswith('fee_reminder_office_'):
        return 'fee_reminder_office'
    return TEMPLATE_KEY[message.kind]


def switches(settings, kind):
    """(on, dry run, send time) of one kind of message."""
    if kind == FEES:
        return settings.fee_enabled, settings.fee_dry_run, settings.fee_send_time
    if kind == MARKS:
        return settings.marks_enabled, settings.marks_dry_run, settings.marks_send_time
    return settings.enabled, settings.dry_run, settings.send_time


def start_run(now=None, ignore_time=False, kind=ABSENCE):
    """Create today's run of `kind` and its message rows if it is on and due. Returns (run, [message ids to send]).

    Returns (None, []) when there is nothing to do: switched off, needs attention, too early, or already run.
    Safe to call every minute and from several workers: only one of them gets to build a given day.
    """
    now = now or timezone.now()
    settings = DigestSettings.current()
    enabled, dry_run, send_time = switches(settings, kind)
    if not enabled or settings.state != DigestSettings.OK:
        return None, []
    local = timezone.localtime(now)
    day = local.date()
    if not ignore_time and local.time() < send_time:
        return None, []
    mode = DigestRun.DRY if dry_run else DigestRun.LIVE
    run, created = DigestRun.objects.get_or_create(kind=kind, date=day, mode=mode, defaults={'started_at': now})
    if not created:
        if run.state == DigestRun.DONE or run.started_at > now - BUILD_TIMEOUT:
            return None, []
        run.started_at = now  # the builder died: resume (rows already written are kept, the unique key stops duplicates)
        run.save(update_fields=['started_at'])
    builder = {FEES: build_fee_messages, MARKS: build_marks_messages}.get(kind, build_messages)
    return run, builder(run, settings, now)


def _status_for(guardian, mode):
    if not whatsapp.can_message(guardian):
        return DigestMessage.SKIPPED_CONSENT
    if not guardian.phone:
        return DigestMessage.SKIPPED_PHONE
    return DigestMessage.DRY_RUN if mode == DigestRun.DRY else DigestMessage.QUEUED


def build_messages(run, settings, now):
    day, mode = run.date, run.mode
    absent = digest.absences_on(day)
    by_guardian, run.unreachable_students = digest.guardians_for(absent, settings.primary_guardian_only)
    college_name = getattr(connection.tenant, 'name', '')
    to_send = []
    for guardian, students in by_guardian.items():
        language = digest.language_for(guardian, settings.default_language)
        params = digest.params_for(guardian, students, absent, day, college_name, language)
        status = _status_for(guardian, mode)
        message, created = DigestMessage.objects.get_or_create(
            kind=ABSENCE, guardian=guardian, digest_date=day, mode=mode,
            defaults={'run': run, 'language': language, 'params': params, 'rendered_text': texts.render(language, params),
                      'template_name': whatsapp.template_name('absence_digest', language), 'status': status})
        if created and status == DigestMessage.QUEUED:
            to_send.append(message.pk)
    run.state, run.finished_at = DigestRun.DONE, timezone.now()
    run.save()
    return to_send


def build_fee_messages(run, settings, now):
    """Fee reminders (docs/FEE_REMINDERS_ACCEPTANCE.md): one message per guardian, all their children due today."""
    from fees import reminders
    day, mode = run.date, run.mode
    due = reminders.due_reminders(day, settings.fee_days_before, settings.fee_every_days, settings.fee_max_overdue)
    by_guardian, run.unreachable_students = digest.guardians_for(due, settings.primary_guardian_only)
    college_name = getattr(connection.tenant, 'name', '')
    links_possible = digest.fee_links_possible()
    to_send = []
    for guardian, students in by_guardian.items():
        if DigestMessage.objects.filter(kind=FEES, guardian=guardian, digest_date=day, mode=mode).exists():
            continue  # resumed run: this guardian's message is already written (and its links made)
        language = digest.language_for(guardian, settings.default_language)
        status = _status_for(guardian, mode)
        with_links = links_possible and status in (DigestMessage.QUEUED, DigestMessage.DRY_RUN)
        params = digest.fee_params_for(guardian, students, due, college_name, language,
                                       make_links=with_links and mode == DigestRun.LIVE, placeholder=with_links)
        key = 'fee_reminder' if links_possible else 'fee_reminder_office'  # never "pay using the link" without a link
        message, created = DigestMessage.objects.get_or_create(
            kind=FEES, guardian=guardian, digest_date=day, mode=mode,
            defaults={'run': run, 'language': language, 'params': params, 'status': status,
                      'rendered_text': texts.render(language, params, kind=key),
                      'template_name': whatsapp.template_name(key, language)})
        if created and status == DigestMessage.QUEUED:
            to_send.append(message.pk)
    run.state, run.finished_at = DigestRun.DONE, timezone.now()
    run.save()
    return to_send


def build_marks_messages(run, settings, now):
    """Marks alerts (docs/MARKS_ALERTS_ACCEPTANCE.md): one message per guardian with each child's new or corrected marks.
    What a message says is recorded per child and assessment (MarksNotice), only when the message is to be sent (or shown in
    a dry run): a guardian without consent today is told later if they say yes in time (M8)."""
    from . import marks
    day, mode = run.date, run.mode
    pending = marks.pending(day, settings.marks_lookback_days, mode)
    by_guardian, run.unreachable_students = digest.guardians_for(pending, settings.primary_guardian_only)
    college_name = getattr(connection.tenant, 'name', '')
    to_send = []
    for guardian, students in by_guardian.items():
        language = digest.language_for(guardian, settings.default_language)
        status = _status_for(guardian, mode)
        params = marks.params_for(guardian, students, pending, college_name, language)
        with transaction.atomic():  # a resumed run finds the guardian's message and writes no second set of notices
            message, created = DigestMessage.objects.get_or_create(
                kind=MARKS, guardian=guardian, digest_date=day, mode=mode,
                defaults={'run': run, 'language': language, 'params': params, 'status': status,
                          'rendered_text': texts.render(language, params, kind='marks_alert'),
                          'template_name': whatsapp.template_name('marks_alert', language)})
            if created and status in (DigestMessage.QUEUED, DigestMessage.DRY_RUN):
                for student in students:
                    for item in pending[student]:
                        MarksNotice.objects.create(message=message, assessment=item.assessment, student=student, mode=mode,
                                                   total=item.total, max_marks=item.max_marks, corrected=item.corrected)
        if created and status == DigestMessage.QUEUED:
            to_send.append(message.pk)
    run.state, run.finished_at = DigestRun.DONE, timezone.now()
    run.save()
    return to_send


# --- sending one message ---------------------------------------------------------------------------------------

def send_message(message_id):
    """Send one queued live message. Returns ('done' | 'retry' | 'skip', retry delay in seconds or None)."""
    with transaction.atomic():
        message = DigestMessage.objects.select_for_update().select_related('guardian').filter(pk=message_id).first()
        if message is None or message.status != DigestMessage.QUEUED or message.mode != DigestRun.LIVE:
            return 'skip', None  # already handled by another worker, or not for sending
        settings = DigestSettings.current()
        if not switches(settings, message.kind)[0]:
            return _finish(message, DigestMessage.CANCELLED, 'This kind of message was switched off.')
        if settings.state != DigestSettings.OK:
            return _finish(message, DigestMessage.CANCELLED, 'Stopped: %s' % settings.state_reason)
        if not whatsapp.can_message(message.guardian):
            return _finish(message, DigestMessage.SKIPPED_CONSENT, 'Consent was withdrawn before sending.')
        message.status, message.attempts = DigestMessage.SENDING, message.attempts + 1
        message.save()
    # The call happens outside the transaction, after `sending` is committed: a crash from here on leaves `sending`,
    # which the sweeper turns into `unknown`. It is never silently sent twice.
    try:
        sent = whatsapp.send_template(message.guardian, template_key(message), message.language, message.params,
                                      credentials_for(settings))
    except whatsapp.ConsentRequired:
        return _finish(message, DigestMessage.SKIPPED_CONSENT, 'Consent was withdrawn before sending.')
    except whatsapp.TransientError as exc:
        if message.attempts < MAX_ATTEMPTS:
            message.status, message.last_error = DigestMessage.QUEUED, str(exc)[:400]
            message.save()
            return 'retry', RETRY_DELAYS[message.attempts - 1]
        return _finish(message, DigestMessage.FAILED, 'Gave up after %d attempts: %s' % (message.attempts, exc))
    except whatsapp.AuthError as exc:
        _needs_attention(settings, 'WhatsApp rejected the access token: %s' % exc)
        return _finish(message, DigestMessage.FAILED, str(exc))
    except (whatsapp.PermanentError, whatsapp.TemplateNotApproved) as exc:
        return _finish(message, DigestMessage.FAILED, str(exc))
    except whatsapp.UnknownOutcome as exc:
        return _finish(message, DigestMessage.UNKNOWN, str(exc))
    except Exception as exc:
        logger.exception('Digest message %s: unexpected error during send', message.pk)
        return _finish(message, DigestMessage.UNKNOWN, 'Unexpected error while sending: %s' % type(exc).__name__)
    with transaction.atomic():
        category = sent.category or DEFAULT_CATEGORY
        message.status, message.wamid, message.sent_at, message.category = DigestMessage.SENT, sent.wamid, timezone.now(), category
        message.billed_rate = UsageRate.rate_on(category, message.digest_date)
        message.last_error = ''
        message.save()
        MessageRoute.objects.get_or_create(wamid=sent.wamid, defaults={'college': connection.tenant})
    return 'done', None


def _finish(message, status, error):
    message.status, message.last_error = status, str(error)[:400]
    message.save()
    return 'done', None


def _needs_attention(settings, reason):
    settings.state, settings.state_reason = DigestSettings.NEEDS_ATTENTION, reason[:300]
    settings.save()


def sweep(now=None):
    """Housekeeping, run every minute: `sending` for too long -> unknown; forgotten `queued` -> ids to send again."""
    now = now or timezone.now()
    for message in DigestMessage.objects.filter(status=DigestMessage.SENDING, updated_at__lt=now - SENDING_TIMEOUT):
        message.status, message.last_error = DigestMessage.UNKNOWN, 'The worker stopped while sending; it may have been sent.'
        message.save()
    return list(DigestMessage.objects.filter(status=DigestMessage.QUEUED, mode=DigestRun.LIVE,
                                             updated_at__lt=now - REQUEUE_AFTER).values_list('pk', flat=True))


# --- sending an "unclear" message again ---------------------------------------------------------------------------

MAX_RESENDS = 3
MAX_RESEND_AGE_DAYS = 7  # an absence notice that old would only confuse a parent


class ResendError(Exception):
    """The resend is refused; the message is safe to show to the admin."""


def resend(message_id, user, now=None):
    """Put an `unknown` live message back in the queue. The caller then hands it to a worker.

    This CAN deliver a second copy: `unknown` means WhatsApp may already have accepted the first one. It is therefore
    never automatic, only for the college admin, only for messages of the last 7 days, at most 3 times, and recorded in
    the audit log with who did it.
    """
    from audit_trail.models import AuditLog
    from main_app.models import CustomUser
    now = now or timezone.now()
    if user is None or user.user_type != CustomUser.COLLEGE_ADMIN:
        raise ResendError('Only the college admin can send a message again.')
    with transaction.atomic():
        message = DigestMessage.objects.select_for_update().filter(pk=message_id).first()
        if message is None:
            raise ResendError('That message does not exist.')
        if message.mode != DigestRun.LIVE or message.status != DigestMessage.UNKNOWN:
            raise ResendError('Only a message whose outcome is unclear can be sent again.')
        if message.wamid:
            raise ResendError('WhatsApp already accepted this message, so it does not need sending again.')
        if message.resend_count >= MAX_RESENDS:
            raise ResendError('This message has already been sent again %d times.' % MAX_RESENDS)
        if (timezone.localtime(now).date() - message.digest_date).days > MAX_RESEND_AGE_DAYS:
            raise ResendError('This message is older than %d days; it is too late to send it.' % MAX_RESEND_AGE_DAYS)
        earlier = message.last_error
        message.status, message.attempts = DigestMessage.QUEUED, 0
        message.resend_count += 1
        message.last_resent_at, message.last_resent_by = now, user.email
        message.last_error = ('Sent again by %s (earlier outcome: %s)' % (user.email, earlier))[:400]
        message.save()
        AuditLog.objects.create(
            action=AuditLog.Action.UPDATE, actor_id=user.pk, actor_email=user.email, actor_role=str(user.user_type),
            model_label='messaging.DigestMessage', object_pk=str(message.pk), object_repr='WhatsApp message #%s resent' % message.pk,
            changes={'status': ['unknown', 'queued'], 'resend_count': [message.resend_count - 1, message.resend_count]})
    return message
