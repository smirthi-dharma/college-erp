"""Onboarding a college from the platform admin (docs/ONBOARDING_ACCEPTANCE.md).

Creating a College creates and migrates its own schema (django-tenants). The first college admin gets no password from
us: they choose it through a one-time link (Django's password-reset token: valid PASSWORD_RESET_TIMEOUT, 3 days, and
spent once the password is set). Every action is written to the college's own audit log with the platform admin's e-mail.
"""
import re

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_tenants.utils import get_public_schema_name, schema_context, tenant_context

from .models import College, Domain

CODE_RE = re.compile(r'^[a-z][a-z0-9]{2,29}$')
RESERVED = {'public', 'www', 'admin', 'api', 'app', 'mail', 'smtp', 'ftp', 'static', 'media', 'staging', 'status', 'help',
            'support', 'billing', 'platform', 'test', 'dev', 'demo', 'information_schema', 'postgres', 'root', 'ns1', 'ns2'}


def domain_for(code):
    return '%s.%s' % (code, settings.COLLEGE_BASE_DOMAIN)


def check(name, code, email):
    """{field: message} for everything wrong; empty when the college can be created."""
    errors = {}
    if not (name or '').strip():
        errors['name'] = 'Enter the college name.'
    elif College.objects.filter(name__iexact=name.strip()).exists():
        errors['name'] = 'A college with this name already exists.'
    if not CODE_RE.match(code or ''):
        errors['code'] = '3 to 30 lowercase letters or digits, starting with a letter (e.g. svce or psgtech).'
    elif code in RESERVED or code.startswith('pg'):
        errors['code'] = 'This code is reserved: choose another.'
    elif College.objects.filter(schema_name=code).exists() or Domain.objects.filter(domain=domain_for(code)).exists():
        errors['code'] = 'This code is already in use.'
    try:
        validate_email((email or '').strip())
    except ValidationError:
        errors['email'] = 'Enter a valid e-mail address.'
    return errors


def audit(college, request, action, detail, changes=None):
    """One entry in the college's own audit log, with the platform admin's e-mail (their account lives elsewhere)."""
    from audit_trail.models import AuditLog
    from audit_trail.signals import _actor
    actor = _actor(request)
    actor.update(actor_id=None, actor_role='', actor_email=getattr(request.user, 'email', '') or '')
    with tenant_context(college):
        AuditLog.objects.create(action=action, model_label='colleges.College', object_pk=str(college.pk),
                                object_repr=detail[:200], changes=changes or {}, **actor)


def set_password_url(request, college, user):
    path = reverse('set_password', kwargs={'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
                                           'token': default_token_generator.make_token(user)})
    port = request.get_port()
    host = college.get_primary_domain().domain + ('' if port in ('80', '443') else ':' + port)
    return '%s://%s%s' % (request.scheme, host, path)


def set_plan(request, college, plan, student_cap):
    from audit_trail.models import AuditLog
    before = (college.plan, college.student_cap)
    if before == (plan, student_cap):
        return False
    college.plan, college.student_cap = plan, student_cap
    with schema_context(get_public_schema_name()):
        college.save(update_fields=['plan', 'student_cap'])
    audit(college, request, AuditLog.Action.UPDATE, 'Plan and student cap changed',
          {'plan': [before[0], plan], 'student_cap': [before[1], student_cap]})
    return True


def create(request, name, code, first_name, last_name, email, plan=College.PILOT, student_cap=None):
    """Create the college, its address and its first college admin. Returns (college, set-password URL)."""
    from audit_trail.models import AuditLog
    from main_app.models import CustomUser
    with schema_context(get_public_schema_name()):  # colleges are created from the public schema; the request's own comes back after
        college = College(schema_name=code, name=name.strip(), onboarded_by=request.user.email, plan=plan, student_cap=student_cap)
        college.save()  # creates and migrates the schema
        Domain.objects.create(tenant=college, domain=domain_for(code), is_primary=True)
    with tenant_context(college):
        # no password: the account cannot log in until its owner sets one through the link
        admin = CustomUser.objects.create_user(email.strip().lower(), None, first_name=first_name.strip(),
                                               last_name=last_name.strip(), user_type=1)
        url = set_password_url(request, college, admin)
    audit(college, request, AuditLog.Action.CREATE, 'College onboarded: %s' % college.name,
          {'address': [None, domain_for(code)], 'first_admin': [None, admin.email], 'plan': [None, plan],
           'student_cap': [None, student_cap]})
    return college, url


def first_admin(college):
    from main_app.models import CustomUser
    with tenant_context(college):
        return CustomUser.objects.filter(user_type=CustomUser.COLLEGE_ADMIN).order_by('pk').first()


def new_link(request, college):
    from audit_trail.models import AuditLog
    with tenant_context(college):
        admin = first_admin(college)
        if admin is None:
            return None
        url = set_password_url(request, college, admin)
    audit(college, request, AuditLog.Action.UPDATE, 'New set-password link for %s' % admin.email)
    return url


def pause(request, college, reason):
    from audit_trail.models import AuditLog
    college.is_active, college.paused_reason, college.paused_at = False, reason.strip()[:300], timezone.now()
    _save(college)
    audit(college, request, AuditLog.Action.UPDATE, 'College paused', {'is_active': [True, False], 'reason': [None, college.paused_reason]})


def resume(request, college):
    from audit_trail.models import AuditLog
    college.is_active, college.paused_reason, college.paused_at = True, '', None
    _save(college)
    audit(college, request, AuditLog.Action.UPDATE, 'College resumed', {'is_active': [False, True]})


def _save(college):
    with schema_context(get_public_schema_name()):
        college.save(update_fields=['is_active', 'paused_reason', 'paused_at'])
