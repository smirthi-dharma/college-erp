"""Privacy notice and DPDP rights requests (docs/DPDP_ACCEPTANCE.md). Only the college admin handles requests (P1);
a student sees and raises their own (P5); the notice is public (P11)."""
import datetime

from django.contrib import messages
from django.db import connection
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from audit_trail.export import log_export
from main_app.access import COLLEGE_ADMIN, STUDENT, public_view, role_required
from main_app.models import Student

from . import services
from .forms import DecisionForm, EraseForm, OwnRequestForm, RequestForm, SettingsForm
from .models import DataRequest, Erasure, PrivacySettings

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
admin_only = role_required(COLLEGE_ADMIN, strict=True)
student_only = role_required(STUDENT, strict=True)


@public_view
@require_GET
def notice(request):
    return render(request, 'privacy/notice.html', {
        'college': connection.tenant, 'settings': PrivacySettings.current(), 'recipients': services.RECIPIENTS})


@admin_only
@require_GET
def home(request):
    today = timezone.localdate()
    requests = (DataRequest.objects.select_related('student__admin')
                .annotate(closed=Case(When(status__in=DataRequest.OPEN, then=Value(0)), default=Value(1), output_field=IntegerField()))
                .order_by('closed', 'due_on', 'pk'))
    show_all = request.GET.get('all') == '1'
    if not show_all:
        requests = requests.filter(Q(status__in=DataRequest.OPEN) | Q(closed_at__gte=timezone.now() - datetime.timedelta(days=90)))
    rows = list(requests[:500])
    return render(request, 'privacy/home.html', {
        'rows': rows, 'show_all': show_all, 'today': today, 'settings': PrivacySettings.current(),
        'overdue': sum(1 for r in rows if r.overdue), 'erasures': Erasure.objects.count(), 'page_title': 'Privacy and data requests'})


@admin_only
def settings_page(request):
    current = PrivacySettings.current()
    form = SettingsForm(request.POST or None, instance=current)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Privacy settings saved.')
        return redirect('privacy_home')
    return render(request, 'privacy/form.html', {'form': form, 'page_title': 'Privacy contact and answer time',
                                                 'intro': 'Shown on the public privacy notice.'})


@admin_only
def request_new(request):
    initial = {'student': request.GET.get('student')} if request.GET.get('student') else None
    form = RequestForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.created_by = request.user
        obj.save()
        messages.success(request, 'Request recorded. Answer by %s.' % obj.due_on.strftime('%d %b %Y'))
        return redirect('privacy_request', pk=obj.pk)
    return render(request, 'privacy/form.html', {'form': form, 'page_title': 'Record a privacy request',
                                                 'intro': 'For a request received by e-mail, letter, phone or at the counter.'})


@admin_only
def request_detail(request, pk):
    obj = get_object_or_404(DataRequest.objects.select_related('student__admin', 'created_by', 'handled_by'), pk=pk)
    form = DecisionForm(request.POST or None, initial={'status': obj.status if obj.status != obj.RECEIVED else obj.IN_PROGRESS,
                                                        'resolution': obj.resolution})
    if request.method == 'POST':
        if not obj.is_open:
            messages.error(request, 'This request is closed.')
            return redirect('privacy_request', pk=pk)
        if form.is_valid():
            services.close(obj, request.user, form.cleaned_data['status'], form.cleaned_data['resolution'].strip())
            messages.success(request, 'Request updated.')
            return redirect('privacy_request', pk=pk)
    erasable = obj.student and obj.kind == obj.ERASURE and obj.is_open
    return render(request, 'privacy/request.html', {
        'obj': obj, 'form': form, 'erasable': erasable, 'page_title': 'Privacy request #%d' % obj.pk})


def _download(student, who):
    log_export('privacy.StudentData', 'Copy of personal data of student #%d (%s)' % (student.pk, who))
    response = HttpResponse(services.export_workbook(student), content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="%s"' % services.export_filename(student)
    response['Cache-Control'] = 'no-store'
    return response


@admin_only
@require_GET
def student_export(request, pk):
    return _download(get_object_or_404(Student.objects.select_related('admin', 'section__batch__programme'), pk=pk), 'college admin')


@admin_only
def student_erase(request, pk):
    student = get_object_or_404(Student.objects.select_related('admin'), pk=pk)
    linked = None
    if request.GET.get('request') or request.POST.get('request'):
        linked = get_object_or_404(DataRequest, pk=request.GET.get('request') or request.POST.get('request'), student=student,
                                   kind=DataRequest.ERASURE, status__in=DataRequest.OPEN)
    problems = services.blockers(student)
    form = EraseForm(request.POST or None)
    if request.method == 'POST' and not problems and form.is_valid():
        if form.cleaned_data['confirm'].strip().lower() != services.confirmation_word(student).strip().lower():
            form.add_error('confirm', 'That does not match. Nothing was erased.')
        else:
            try:
                services.erase(student, request.user, linked)
            except ValueError as error:  # something changed since the page was shown
                messages.error(request, str(error))
                return redirect('privacy_erase', pk=pk)
            messages.success(request, "Personal data erased. Academic, fees and consent records are kept without the student's details.")
            return redirect('privacy_request', pk=linked.pk) if linked else redirect('privacy_home')
    return render(request, 'privacy/erase.html', {
        'student': student, 'problems': problems, 'form': form, 'linked': linked,
        'word_kind': 'roll number' if student.roll_number else 'e-mail', 'page_title': 'Erase personal data'})


@student_only
def me(request):
    student = get_object_or_404(Student, admin=request.user)
    form = OwnRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if services.open_count(student) >= services.MAX_OPEN_PER_STUDENT:
            form.add_error(None, 'You already have %d open requests. Please wait for an answer first.' % services.MAX_OPEN_PER_STUDENT)
        else:
            obj = form.save(commit=False)
            obj.student, obj.created_by = student, request.user
            obj.requester_name = ('%s %s' % (request.user.first_name, request.user.last_name)).strip()
            obj.relation, obj.channel = DataRequest.SELF, DataRequest.PORTAL
            obj.save()
            messages.success(request, 'Request sent. The college will answer by %s.' % obj.due_on.strftime('%d %b %Y'))
            return redirect('privacy_me')
    return render(request, 'privacy/me.html', {
        'form': form, 'requests': DataRequest.objects.filter(student=student), 'settings': PrivacySettings.current(),
        'page_title': 'My data and privacy'})


@student_only
@require_GET
def me_export(request):
    student = get_object_or_404(Student.objects.select_related('admin', 'section__batch__programme'), admin=request.user)
    return _download(student, 'the student')
