"""Certificate pages (docs/CERTIFICATES_ACCEPTANCE.md). The admin issues and cancels; Management reads; anyone can check a code."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from fees.models import FeeSettings
from main_app.access import COLLEGE_ADMIN, MANAGEMENT, public_view, role_required
from main_app.models import Student

from . import services
from .forms import BonafideForm, CancelForm, SettingsForm, TcForm
from .models import Certificate, CertificateSettings

can_look = role_required(COLLEGE_ADMIN, MANAGEMENT, strict=True)
admin_only = role_required(COLLEGE_ADMIN, strict=True)


@can_look
@require_GET
def certificate_list(request):
    q = (request.GET.get('q') or '').strip()
    found = []
    if q and request.user.user_type == COLLEGE_ADMIN:
        found = list(Student.objects.filter(Q(roll_number__iexact=q) | Q(admin__first_name__icontains=q) | Q(admin__last_name__icontains=q))
                     .select_related('admin', 'section__batch__programme').order_by('roll_number')[:20])
    certificates = Certificate.objects.select_related('student__admin').order_by('-created_at', '-pk')
    kind = request.GET.get('kind')
    if kind in dict(Certificate.KINDS):
        certificates = certificates.filter(kind=kind)
    page = Paginator(certificates, 50).get_page(request.GET.get('page'))
    return render(request, 'certificates/list.html', {'page_title': 'Certificates', 'page': page, 'q': q, 'found': found,
                                                      'kind': kind, 'kinds': Certificate.KINDS})


def _student(pk):
    return get_object_or_404(Student.objects.select_related('admin', 'section__batch__programme'), pk=pk)


def _student_page(request, student, bonafide=None, tc=None, status=200):
    return render(request, 'certificates/student.html', {
        'page_title': 'Certificates: %s' % student, 'student': student, 'parent': services.primary_parent(student),
        'certificates': student.certificates.order_by('-created_at', '-pk'),
        'has_tc': student.certificates.filter(kind=Certificate.TC, status=Certificate.VALID).exists(),
        'warnings': services.tc_warnings(student), 'bonafide': bonafide or BonafideForm(), 'tc': tc or TcForm(),
    }, status=status)


@admin_only
@require_GET
def certificate_student(request, pk):
    return _student_page(request, _student(pk))


@admin_only
@require_POST
def certificate_bonafide(request, pk):
    student = _student(pk)
    form = BonafideForm(request.POST)
    if form.is_valid():
        try:
            certificate = services.issue_bonafide(student, form.cleaned_data['purpose_text'], request.user)
        except services.CertificateError as error:
            messages.error(request, str(error))
            return _student_page(request, student, bonafide=form, status=400)
        messages.success(request, 'Issued %s.' % certificate.display_number)
        return redirect('certificate_print', pk=certificate.pk)
    return _student_page(request, student, bonafide=form, status=400)


@admin_only
@require_POST
def certificate_tc(request, pk):
    student = _student(pk)
    form = TcForm(request.POST)
    if form.is_valid() and not form.cleaned_data['confirm']:
        form.add_error('confirm', 'Tick this to confirm you have seen the warnings.')
    if form.is_valid():
        data = form.cleaned_data
        try:
            certificate = services.issue_tc(student, request.user, data['date_of_leaving'], data['reason_text'], data['conduct'], data['remarks'])
        except services.CertificateError as error:
            messages.error(request, str(error))
            return _student_page(request, student, tc=form, status=400)
        messages.success(request, 'Issued %s.' % certificate.display_number)
        return redirect('certificate_print', pk=certificate.pk)
    return _student_page(request, student, tc=form, status=400)


def _letterhead():
    settings = CertificateSettings.current()
    return {'college': connection.tenant.name, 'settings': settings,
            'address': settings.address or FeeSettings.current().college_address}


@can_look
@require_GET
def certificate_print(request, pk):
    certificate = get_object_or_404(Certificate.objects.select_related('issued_by', 'cancelled_by'), pk=pk)
    verify_url = request.build_absolute_uri('/verify/%s/' % certificate.code)
    return render(request, 'certificates/print.html', dict(_letterhead(), certificate=certificate, verify_url=verify_url,
                                                          cancel_form=CancelForm(), page_title=certificate.display_number))


@admin_only
@require_POST
def certificate_cancel(request, pk):
    certificate = get_object_or_404(Certificate, pk=pk)
    form = CancelForm(request.POST)
    try:
        if not form.is_valid():
            raise services.CertificateError('Give a reason of 5 to 300 characters.')
        services.cancel(certificate, form.cleaned_data['reason'], request.user)
        messages.success(request, 'Cancelled %s.' % certificate.display_number)
    except services.CertificateError as error:
        messages.error(request, str(error))
    return redirect('certificate_print', pk=certificate.pk)


@admin_only
@require_http_methods(['GET', 'POST'])
def certificate_settings(request):
    settings = CertificateSettings.current()
    form = SettingsForm(request.POST or None, instance=settings)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Certificate settings saved.')
        return redirect('certificate_settings')
    return render(request, 'certificates/settings.html', {'page_title': 'Certificate settings', 'form': form},
                  status=400 if request.method == 'POST' else 200)


@public_view
@require_GET
def certificate_verify(request, code):
    """Anyone with the code sees only what proves the certificate (C11). Same page for every unknown code."""
    certificate = Certificate.objects.filter(code=code.strip().upper()).first() if len(code) <= 20 else None
    if certificate is None:
        response = render(request, 'certificates/verify.html', {'college': connection.tenant.name, 'certificate': None}, status=404)
    else:
        response = render(request, 'certificates/verify.html', {'college': connection.tenant.name, 'certificate': certificate})
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response

