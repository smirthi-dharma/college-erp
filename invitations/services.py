"""Login invitations for people who never set a password (docs/INVITATIONS_ACCEPTANCE.md, V1-V6)."""
import datetime
import logging

from django.conf import settings
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMessage
from django.db import connection
from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from main_app.models import CustomUser

from .models import Invitation

logger = logging.getLogger(__name__)

MAX_PER_CLICK = 2000
INLINE_MAX = 50  # sent while the page waits when the background worker is down
MAX_PER_PERSON = 5
GAP = datetime.timedelta(hours=24)
GROUPS = [('staff', 'Teachers'), ('students', 'Students'), ('accounts', 'Accounts staff'), ('management', 'Principal / Management')]
ROLE_OF = {'staff': CustomUser.STAFF, 'students': CustomUser.STUDENT, 'accounts': CustomUser.ACCOUNTS,
           'management': CustomUser.MANAGEMENT}


NO_PASSWORD = Q(password__startswith=UNUSABLE_PASSWORD_PREFIX)  # set_unusable_password() writes this prefix


def without_password():
    """Active people who never set a password."""
    return CustomUser.objects.filter(NO_PASSWORD, is_active=True)


def group_members(group, section_id=None):
    qs = without_password().filter(user_type=ROLE_OF[group])
    if group == 'students' and section_id:
        qs = qs.filter(student__section_id=section_id)
    return qs


def with_history(qs, now=None):
    """Annotate sent count and last sent time (failed attempts do not count)."""
    return qs.annotate(sent_count=Count('invitations', filter=Q(invitations__status=Invitation.SENT)),
                       last_sent=Max('invitations__sent_at', filter=Q(invitations__status=Invitation.SENT)))


def may_invite(qs, now=None):
    now = now or timezone.now()
    return with_history(qs).filter(Q(last_sent__isnull=True) | Q(last_sent__lte=now - GAP), sent_count__lt=MAX_PER_PERSON)


def link_for(user, base_url):
    path = reverse('set_password', kwargs={'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
                                           'token': default_token_generator.make_token(user)})
    return base_url.rstrip('/') + path


def message_for(user, link):
    college = getattr(connection.tenant, 'name', 'Your college')
    hours = settings.PASSWORD_RESET_TIMEOUT // 3600
    body = ('Dear %s,\n\n%s now uses an online college system. Your login is this e-mail address: %s\n\n'
            'Choose your password here (the link works once and for %d days):\n%s\n\n'
            'Then log in at %s\n\nIf you did not expect this e-mail, ignore it; nothing happens without the link.\n- %s'
            % (user.first_name or user.email, college, user.email, hours // 24, link, link.split('/set-password/')[0] + '/', college))
    sender = '"%s" <%s>' % (college.replace('"', ''), settings.DEFAULT_FROM_EMAIL.split('<')[-1].rstrip('>'))
    return EmailMessage('Your login for %s' % college, body, sender, [user.email])


def send_to(user_ids, sent_by_email, base_url, now=None):
    """Send to each id still allowed (checked again here: two clicks or two workers send once). Returns (sent, failed)."""
    sent = failed = 0
    for user in may_invite(without_password().filter(pk__in=list(user_ids)[:MAX_PER_CLICK]), now).order_by('pk'):
        try:
            message_for(user, link_for(user, base_url)).send()
        except Exception as error:  # noqa: BLE001 - any mail failure is recorded and the batch goes on
            Invitation.objects.create(user=user, sent_by_email=sent_by_email, status=Invitation.FAILED, error=str(error)[:300])
            failed += 1
        else:
            Invitation.objects.create(user=user, sent_by_email=sent_by_email, status=Invitation.SENT)
            sent += 1
    return sent, failed


class QueueDown(Exception):
    """The background worker cannot be reached and the batch is too big to send while the page waits."""


def queue(request, user_ids, label):
    """Hand the sending to the background worker; if it cannot be reached, send a small batch at once (up to
    INLINE_MAX) or raise QueueDown. The batch's audit entry is written only once the sending is under way.
    Returns (queued in the background, sent now, failed now)."""
    from audit_trail.models import AuditLog
    from audit_trail.signals import _actor

    from .tasks import send_invitations
    ids = list(user_ids)[:MAX_PER_CLICK]
    if not ids:
        return 0, 0, 0
    base_url = request.build_absolute_uri('/')
    queued = sent = failed = 0
    try:
        send_invitations.delay(connection.schema_name, ids, request.user.email, base_url)
        queued = len(ids)
    except Exception:  # noqa: BLE001 - the broker (Redis) is down or unreachable
        logger.warning('Invitation queue unreachable; %d invitation(s) %s', len(ids),
                       'sent at once' if len(ids) <= INLINE_MAX else 'not sent')
        if len(ids) > INLINE_MAX:
            raise QueueDown() from None
        sent, failed = send_to(ids, request.user.email, base_url)
    AuditLog.objects.create(action=AuditLog.Action.CREATE, model_label='invitations.Invitation', object_pk='',
                            object_repr=('Login invitations: %s' % label)[:200], changes={'people': [None, len(ids)]},
                            **_actor(request))
    return queued, sent, failed
