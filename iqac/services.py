"""Who is an IQAC member (docs/IQAC_ACCEPTANCE.md): an active teacher the college admin ticked. Looked up per request."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.utils.functional import SimpleLazyObject

from main_app.models import CustomUser, Staff


def is_member(user):
    if not getattr(user, 'is_authenticated', False) or user.user_type != CustomUser.STAFF or not user.is_active:
        return False
    cached = getattr(user, '_iqac_member', None)
    if cached is None:
        cached = Staff.objects.filter(admin=user, iqac_member=True).exists()
        user._iqac_member = cached
    return cached


def admin_or_member(user):
    return user.user_type == CustomUser.COLLEGE_ADMIN or is_member(user)


def require_admin_or_member(view):
    """Use under @role_required(COLLEGE_ADMIN, STAFF, ...): a teacher who is not an IQAC member gets 403."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.user_type == CustomUser.STAFF and not is_member(request.user):
            raise PermissionDenied('This page is for the IQAC.')
        return view(request, *args, **kwargs)
    return wrapper


def teachers():
    return Staff.objects.filter(admin__is_active=True, admin__user_type=CustomUser.STAFF).select_related('admin', 'department')


def set_members(member_ids):
    """Tick exactly these teachers. Saved one by one so every change is an audit entry. Returns the number changed."""
    wanted, changed = set(member_ids), 0
    for staff in teachers():
        should = staff.pk in wanted
        if staff.iqac_member != should:
            staff.iqac_member = should
            staff.save()
            changed += 1
    return changed


def context(request):
    """`iqac_member` for the sidebar, looked up only when a template uses it."""
    return {'iqac_member': SimpleLazyObject(lambda: is_member(request.user))}
