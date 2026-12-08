"""The student cap of the college's subscription (docs/INVITATIONS_ACCEPTANCE.md, V7). Counted: active students."""
from django.db import connection


def usage():
    """(active students, cap or None) for the current college."""
    from main_app.models import CustomUser
    used = CustomUser.objects.filter(user_type=CustomUser.STUDENT, is_active=True).count()
    return used, getattr(connection.tenant, 'student_cap', None)


def refusal(adding):
    """Why `adding` new students cannot be added, or '' when they can."""
    used, cap = usage()
    if cap is None or used + adding <= cap:
        return ''
    return ('Your subscription allows %d active students and you have %d, so %d new student%s cannot be added. '
            'Ask us to raise the student cap.' % (cap, used, adding, '' if adding == 1 else 's'))
