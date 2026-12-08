from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from main_app.access import COLLEGE_ADMIN, STUDENT, public_view, role_required
from main_app.models import Student

from .exports import EXPORT_SCOPE_VERSION, build_student_export
from .forms import AdminIntakeForm, PrivacyNoticeForm, RequestReviewForm, StudentRequestForm
from .models import CollegePrivacyNotice, DataRightsExportLog, DataRightsRequest


def _student_for(user):
    return get_object_or_404(Student, admin=user)


@public_view
@require_GET
def privacy_notice(request):
    notice = CollegePrivacyNotice.objects.filter(pk=1).first()
    tenant = getattr(request, 'tenant', None)
    return render(request, 'privacy_rights/notice.html', {
        'notice': notice,
        'college_name': getattr(tenant, 'name', 'College'),
        'page_title': 'Privacy notice',
    })


@role_required(COLLEGE_ADMIN, strict=True)
@require_http_methods(['GET', 'POST'])
def privacy_notice_settings(request):
    notice, _created = CollegePrivacyNotice.objects.get_or_create(pk=1)
    form = PrivacyNoticeForm(request.POST or None, instance=notice)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'The college privacy notice and contact details were saved.')
        return redirect('privacy_notice_settings')
    return render(request, 'privacy_rights/notice_settings.html', {
        'form': form,
        'page_title': 'College privacy notice settings',
    })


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
    is_admin = request.user.user_type == COLLEGE_ADMIN
    cases = DataRightsRequest.objects.select_related('student__admin', 'guardian', 'created_by')
    if not is_admin:
        cases = cases.filter(student=_student_for(request.user))
    case = get_object_or_404(cases, pk=pk)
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


@role_required(COLLEGE_ADMIN, STUDENT, strict=True)
@require_GET
def request_export(request, pk):
    is_admin = request.user.user_type == COLLEGE_ADMIN
    cases = DataRightsRequest.objects.select_related('student__admin')
    if not is_admin:
        cases = cases.filter(student=_student_for(request.user))
    case = get_object_or_404(cases, pk=pk)
    if (case.request_type != DataRightsRequest.ACCESS or case.student_id is None
            or case.identity_status != DataRightsRequest.VERIFIED
            or case.status == DataRightsRequest.DECLINED):
        raise PermissionDenied('Only a verified student access request can generate an export.')

    content, digest = build_student_export(case.student)
    DataRightsExportLog.objects.create(
        request=case,
        exported_by_id=request.user.pk,
        exported_by_email=request.user.email,
        exported_by_role=request.user.user_type,
        student_id=case.student_id,
        content_digest=digest,
        scope_version=EXPORT_SCOPE_VERSION,
        generated_at=timezone.now(),
    )
    response = HttpResponse(content, content_type='application/json; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="student-data-request-%s.json"' % case.pk
    response['Cache-Control'] = 'private, no-store, max-age=0'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
