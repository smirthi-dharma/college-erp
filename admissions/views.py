from pathlib import Path

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from main_app.access import COLLEGE_ADMIN, role_required

from . import services
from .forms import (
    AdmissionApplicationFilterForm,
    AdmissionApplicationForm,
    AdmissionCycleForm,
    ApplicationDocumentForm,
    ApplicationDocumentReviewForm,
    ApplicationEnrollmentForm,
    ApplicationReviewForm,
    ApplicationTransitionForm,
)
from .models import AdmissionApplication, AdmissionCycle, ApplicationDocument

admin_only = role_required(COLLEGE_ADMIN, strict=True)


@admin_only
def application_list(request):
    filters = AdmissionApplicationFilterForm(request.GET or None)
    applications = AdmissionApplication.objects.select_related('cycle__programme', 'enrolled_student__admin')
    if filters.is_valid():
        query = filters.cleaned_data['q'].strip()
        if query:
            search = (Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query)
                      | Q(phone__icontains=query) | Q(cycle__name__icontains=query)
                      | Q(cycle__programme__name__icontains=query))
            number = query.rsplit('-', maxsplit=1)[-1]
            if number.isdigit():
                search |= Q(pk=int(number))
            applications = applications.filter(search)
        if filters.cleaned_data['cycle']:
            applications = applications.filter(cycle=filters.cleaned_data['cycle'])
        if filters.cleaned_data['programme']:
            applications = applications.filter(cycle__programme=filters.cleaned_data['programme'])
        if filters.cleaned_data['status']:
            applications = applications.filter(status=filters.cleaned_data['status'])
    page_obj = Paginator(applications, 25).get_page(request.GET.get('page'))
    return render(request, 'admissions/application_list.html', {
        'filters': filters,
        'page_obj': page_obj,
        'page_title': 'Admissions',
    })


@admin_only
def cycle_list(request):
    return render(request, 'admissions/cycle_list.html', {
        'cycles': AdmissionCycle.objects.select_related('programme').annotate(application_count=Count('applications')),
        'page_title': 'Admission cycles',
    })


@admin_only
def cycle_create(request):
    form = AdmissionCycleForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        cycle = form.save(commit=False)
        cycle.created_by = request.user
        try:
            with transaction.atomic():
                cycle.save()
        except IntegrityError:
            form.add_error('name', 'A cycle with this name already exists for the programme.')
        else:
            messages.success(request, 'Admission cycle created.')
            return redirect(reverse('admission_cycle_list'))
    return render(request, 'admissions/cycle_form.html', {
        'form': form,
        'page_title': 'Create admission cycle',
    })


@admin_only
def cycle_edit(request, pk):
    cycle = get_object_or_404(AdmissionCycle.objects.select_related('programme'), pk=pk)
    form = AdmissionCycleForm(request.POST or None, instance=cycle)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error('name', 'A cycle with this name already exists for the programme.')
        else:
            messages.success(request, 'Admission cycle updated.')
            return redirect(reverse('admission_cycle_list'))
    return render(request, 'admissions/cycle_form.html', {
        'form': form,
        'cycle': cycle,
        'page_title': 'Edit admission cycle',
    })


@admin_only
def application_create(request):
    form = AdmissionApplicationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        application = form.save(commit=False)
        application.created_by = request.user
        try:
            with transaction.atomic():
                application.save()
        except IntegrityError:
            form.add_error('email', 'An application with this email already exists in the selected cycle.')
        else:
            messages.success(request, f'Application {application.application_number} created.')
            return redirect(reverse('admission_application_detail', args=[application.pk]))
    return render(request, 'admissions/application_form.html', {
        'form': form,
        'page_title': 'Add applicant',
    })


@admin_only
def application_edit(request, pk):
    application = get_object_or_404(AdmissionApplication.objects.select_related('cycle__programme'), pk=pk)
    if application.status not in (AdmissionApplication.SUBMITTED, AdmissionApplication.UNDER_REVIEW):
        messages.error(request, 'Applicant details are locked after an offer decision.')
        return redirect(reverse('admission_application_detail', args=[application.pk]))
    form = AdmissionApplicationForm(request.POST or None, instance=application)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error('email', 'An application with this email already exists in the selected cycle.')
        else:
            messages.success(request, 'Applicant details updated.')
            return redirect(reverse('admission_application_detail', args=[application.pk]))
    return render(request, 'admissions/application_form.html', {
        'application': application,
        'form': form,
        'page_title': f'Edit {application.application_number}',
    })


@admin_only
def application_detail(request, pk):
    application = get_object_or_404(
        AdmissionApplication.objects.select_related('cycle__programme', 'enrolled_student__admin'), pk=pk)
    documents = application.documents.select_related('uploaded_by', 'reviewed_by')
    transition_form = ApplicationTransitionForm(application)
    return render(request, 'admissions/application_detail.html', {
        'application': application,
        'documents': documents,
        'document_form': ApplicationDocumentForm(),
        'review_form': ApplicationReviewForm(instance=application),
        'transition_form': transition_form,
        'enrollment_form': ApplicationEnrollmentForm(application),
        'allowed_transitions': services.ALLOWED_TRANSITIONS.get(application.status, ()),
        'page_title': application.application_number,
    })


@admin_only
@require_POST
def application_review(request, pk):
    application = get_object_or_404(AdmissionApplication, pk=pk)
    if application.status not in (AdmissionApplication.SUBMITTED, AdmissionApplication.UNDER_REVIEW):
        messages.error(request, 'Review notes are locked after an offer decision.')
        return redirect(reverse('admission_application_detail', args=[application.pk]))
    form = ApplicationReviewForm(request.POST, instance=application)
    if form.is_valid():
        with transaction.atomic():
            form.save()
        messages.success(request, 'Review notes saved.')
    else:
        messages.error(request, 'Review notes could not be saved.')
    return redirect(reverse('admission_application_detail', args=[application.pk]))


@admin_only
@require_POST
def application_transition(request, pk):
    application = get_object_or_404(AdmissionApplication, pk=pk)
    form = ApplicationTransitionForm(application, request.POST)
    if not form.is_valid():
        messages.error(request, 'That status change is not available.')
        return redirect(reverse('admission_application_detail', args=[application.pk]))
    try:
        services.transition_application(application, form.cleaned_data['status'])
    except services.AdmissionWorkflowError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Application moved to {application.get_status_display().lower()}.')
    return redirect(reverse('admission_application_detail', args=[application.pk]))


@admin_only
@require_POST
def application_document_upload(request, pk):
    application = get_object_or_404(AdmissionApplication, pk=pk)
    form = ApplicationDocumentForm(request.POST, request.FILES)
    if form.is_valid():
        document = form.save(commit=False)
        document.uploaded_by = request.user
        original_name = document.file.name
        try:
            with transaction.atomic():
                application = AdmissionApplication.objects.select_for_update().get(pk=application.pk)
                if application.status in (AdmissionApplication.ENROLLED, AdmissionApplication.REJECTED, AdmissionApplication.WITHDRAWN):
                    raise services.AdmissionWorkflowError('Documents cannot be added at this application stage.')
                document.application = application
                document.save()
        except services.AdmissionWorkflowError as exc:
            messages.error(request, str(exc))
        except Exception:
            if document.file.name and document.file.name != original_name:
                document.file.storage.delete(document.file.name)
            raise
        else:
            messages.success(request, 'Document added for review.')
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect(reverse('admission_application_detail', args=[application.pk]))


@admin_only
@require_POST
def application_document_review(request, pk):
    document = get_object_or_404(ApplicationDocument.objects.select_related('application'), pk=pk)
    if document.review_status != ApplicationDocument.PENDING:
        messages.error(request, 'This document was already reviewed. Upload a replacement as a new document.')
        return redirect(reverse('admission_application_detail', args=[document.application_id]))
    form = ApplicationDocumentReviewForm(request.POST)
    if form.is_valid():
        try:
            services.review_document(
                document,
                form.cleaned_data['review_status'],
                form.cleaned_data['review_note'],
                request.user,
            )
        except services.AdmissionWorkflowError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Document review saved.')
    else:
        messages.error(request, 'Choose a review result and add a note when requesting a replacement.')
    return redirect(reverse('admission_application_detail', args=[document.application_id]))


@admin_only
@require_POST
def application_enroll(request, pk):
    application = get_object_or_404(AdmissionApplication.objects.select_related('cycle__programme'), pk=pk)
    form = ApplicationEnrollmentForm(application, request.POST)
    if form.is_valid():
        try:
            student = services.enroll_application(
                application,
                form.cleaned_data['section'],
                form.cleaned_data['roll_number'],
            )
        except (IntegrityError, ValidationError, services.AdmissionWorkflowError) as exc:
            messages.error(request, '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        else:
            messages.success(
                request,
                f'{student.admin.get_full_name()} enrolled. The student can set a password through Forgot password once college email delivery is configured.',
            )
    else:
        for error in form.non_field_errors():
            messages.error(request, error)
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect(reverse('admission_application_detail', args=[application.pk]))


@admin_only
@require_GET
def application_document_download(request, pk):
    document = get_object_or_404(ApplicationDocument.objects.select_related('application'), pk=pk)
    extension = Path(document.file.name).suffix.lower()
    content_types = {
        '.pdf': 'application/pdf',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.webp': 'image/webp',
    }
    content_type = content_types.get(extension)
    if content_type is None:
        raise Http404('Document not found.')
    try:
        handle = document.file.open('rb')
    except (FileNotFoundError, OSError, ValueError):
        raise Http404('Document not found.') from None
    response = FileResponse(
        handle,
        content_type=content_type,
        as_attachment=True,
        filename=f'{document.get_document_type_display()}{extension}',
    )
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
