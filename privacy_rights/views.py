from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from main_app.access import COLLEGE_ADMIN, STUDENT, role_required
from main_app.models import Student

from .forms import AdminIntakeForm, RequestReviewForm, StudentRequestForm
from .models import DataRightsRequest


def _student_for(user):
    return get_object_or_404(Student, admin=user)


@role_required(COLLEGE_ADMIN, STUDENT, strict=True)
@require_GET
def request_list(request):
    if request.user.user_type == COLLEGE_ADMIN:
        rows = DataRightsRequest.objects.select_related('student__admin', 'guardian', 'created_by')
    else:
        rows = DataRightsRequest.objects.filter(student=_student_for(request.user))
    page = Paginator(rows, 50).get_page(request.GET.get('page'))
    return render(request, 'privacy_rights/request_list.html', {
        'requests': page,
        'is_college_admin': request.user.user_type == COLLEGE_ADMIN,
        'page_title': 'Data rights requests',
    })


@role_required(COLLEGE_ADMIN, STUDENT, strict=True)
@require_http_methods(['GET', 'POST'])
def request_new(request):
    is_admin = request.user.user_type == COLLEGE_ADMIN
    form_class = AdminIntakeForm if is_admin else StudentRequestForm
    student = None if is_admin else _student_for(request.user)
    instance = None if is_admin else DataRightsRequest(
        student=student, intake_channel=DataRightsRequest.PORTAL, created_by=request.user)
    form = form_class(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        case = form.save(commit=False)
        if is_admin:
            case.identity_status = DataRightsRequest.PENDING
        else:
            case.student = student
            case.intake_channel = DataRightsRequest.PORTAL
        case.created_by = request.user
        case.full_clean()
        case.save()
        messages.success(request, 'The privacy request has been recorded for college review.')
        return redirect('privacy_request_detail', pk=case.pk)
    return render(request, 'privacy_rights/request_new.html', {
        'form': form,
        'is_college_admin': is_admin,
        'page_title': 'Record a data rights request' if is_admin else 'Make a privacy request',
    })


@role_required(COLLEGE_ADMIN, STUDENT, strict=True)
@require_GET
def request_detail(request, pk):
    case = get_object_or_404(
        DataRightsRequest.objects.select_related('student__admin', 'guardian', 'created_by'), pk=pk)
    is_admin = request.user.user_type == COLLEGE_ADMIN
    if not is_admin and case.student_id != _student_for(request.user).pk:
        raise PermissionDenied
    return render(request, 'privacy_rights/request_detail.html', {
        'case': case,
        'is_college_admin': is_admin,
        'page_title': 'Privacy request #%s' % case.pk,
        'review_form': RequestReviewForm(instance=case) if is_admin else None,
    })


@role_required(COLLEGE_ADMIN, strict=True)
@require_POST
def request_review(request, pk):
    case = get_object_or_404(DataRightsRequest, pk=pk)
    form = RequestReviewForm(request.POST, instance=case)
    if form.is_valid():
        form.save()
        messages.success(request, 'The request review was saved.')
    else:
        errors = '; '.join(str(error) for error_list in form.errors.values() for error in error_list)
        messages.error(request, 'The review was not saved. %s' % errors)
    return redirect('privacy_request_detail', pk=case.pk)
