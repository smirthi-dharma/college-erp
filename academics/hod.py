"""The head of department's scope (docs/HOD_ACCEPTANCE.md). A head is a teacher (role STAFF) named on a Department; their
department is the department's programmes, and through them its subjects, batches, sections, classes and students."""
from django.utils.functional import SimpleLazyObject

from main_app.models import CustomUser, Student

from .models import Batch, Department, Section, Subject, SubjectOffering


def department_of(user):
    """The department this user heads, or None (only a teacher can be a head)."""
    if not getattr(user, 'is_authenticated', False) or user.user_type != CustomUser.STAFF:
        return None
    cached = getattr(user, '_headed_department', 'unset')
    if cached == 'unset':
        cached = Department.objects.filter(head__admin=user).first()
        user._headed_department = cached
    return cached


def students(department):
    return Student.objects.filter(section__batch__programme__department=department)


def sections(department):
    return Section.objects.filter(batch__programme__department=department)


def offerings(department):
    return SubjectOffering.objects.filter(section__batch__programme__department=department)


def subjects(department):
    return Subject.objects.filter(programme__department=department)


def batches(department):
    return Batch.objects.filter(programme__department=department)


def context(request):
    """`hod_department` for the sidebar, looked up only when a template uses it."""
    return {'hod_department': SimpleLazyObject(lambda: department_of(request.user))}
