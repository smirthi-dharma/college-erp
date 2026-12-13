"""CO-PO pages (docs/CO_PO_ACCEPTANCE.md, C9): the college admin sets outcomes, maps and rules; a teacher handles the
assessments and marks of their own offerings; Management reads attainment. Every view declares its roles."""
import io

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook

from academics import hod
from academics.models import Batch, Programme, Regulation, Subject, SubjectOffering
from audit_trail.export import log_export
from bulk_import.services import safe_cell
from iqac import services as iqac
from main_app.access import COLLEGE_ADMIN, MANAGEMENT, STAFF, role_required
from main_app.models import Student

from . import services
from .forms import AssessmentForm, COForm, POSetForm, PSOForm, QuestionForm, ReasonForm, RuleForm
from .models import (
    CO_WARN,
    MAX_PSOS,
    PSO_WARN,
    REFERENCE,
    Assessment,
    AttainmentRule,
    CoPoMap,
    CourseOutcome,
    Mark,
    ProgrammeOutcome,
    Question,
    QuestionCO,
    RegulationOutcomes,
    outcomes_for,
    po_set_for,
    rule_for,
)

admin_only = role_required(COLLEGE_ADMIN, strict=True)
teachers = role_required(COLLEGE_ADMIN, STAFF, strict=True)
readers = role_required(COLLEGE_ADMIN, STAFF, MANAGEMENT, strict=True)
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _own(request, offering):
    return offering.faculty.admin_id == request.user.pk


def _in_my_department(request, programme_id):
    department = hod.department_of(request.user)
    return department is not None and Programme.objects.filter(pk=programme_id, department=department).exists()


def _offering(request, pk, write=False):
    """Admin and Management: any offering. A teacher: their own. A head of department may also read (never write) the
    department's offerings taught by others (docs/HOD_ACCEPTANCE.md, H7); an IQAC member may read every offering
    (docs/IQAC_ACCEPTANCE.md, Q3)."""
    offering = get_object_or_404(SubjectOffering.objects.select_related('subject__programme', 'section__batch', 'term', 'faculty__admin'), pk=pk)
    if request.user.user_type == STAFF and not _own(request, offering):
        if write or not (iqac.is_member(request.user) or _in_my_department(request, offering.section.batch.programme_id)):
            raise PermissionDenied('This offering is taught by another teacher.')
    return offering


def _assessment(request, pk):
    """Assessment pages change questions, marks or the lock: only the offering's own teacher (or the college admin)."""
    assessment = get_object_or_404(Assessment.objects.select_related('offering'), pk=pk)
    _offering(request, assessment.offering_id, write=True)
    return assessment


def _can_edit_subject(request, subject):
    if request.user.user_type == COLLEGE_ADMIN:
        return True
    return request.user.user_type == STAFF and _in_my_department(request, subject.programme_id)


# --- overview ----------------------------------------------------------------------------------------------------------

@readers
@require_GET
def obe_home(request):
    offerings = SubjectOffering.objects.select_related('subject', 'section__batch', 'term').annotate(n=Count('assessments'))
    if request.user.user_type == STAFF:
        department = hod.department_of(request.user)
        context = {'offerings': offerings.filter(faculty__admin=request.user), 'page_title': 'CO-PO attainment'}
        if department is not None:
            context.update({
                'department': department,
                'dept_offerings': offerings.filter(section__batch__programme__department=department).exclude(faculty__admin=request.user)
                .select_related('faculty__admin').order_by('subject__code'),
                'dept_subjects': hod.subjects(department).select_related('programme').annotate(n=Count('course_outcomes'))
                .order_by('programme__code', 'semester', 'code'),
                'dept_batches': hod.batches(department).select_related('programme').order_by('programme__code', '-start_year')})
        if iqac.is_member(request.user):
            context.update({
                'iqac': True,
                'iqac_offerings': offerings.exclude(faculty__admin=request.user).select_related('faculty__admin')
                .order_by('section__batch__programme__code', 'subject__code'),
                'iqac_batches': Batch.objects.select_related('programme').order_by('programme__code', '-start_year'),
                'iqac_regulations': Regulation.objects.select_related('programme').order_by('programme__code', 'name')})
        return render(request, 'obe/home_staff.html', context)
    regulations = [(r, rule_for(r.pk), REFERENCE['po_sets'][po_set_for(r.pk)]['framework']) for r in Regulation.objects.select_related('programme')]
    subjects = Subject.objects.select_related('programme').annotate(n=Count('course_outcomes')).order_by('programme__code', 'semester', 'code')
    return render(request, 'obe/home.html', {
        'regulations': regulations, 'subjects': subjects, 'programmes': Programme.objects.order_by('code'),
        'batches': Batch.objects.select_related('programme').order_by('programme__code', '-start_year'),
        'offerings': offerings.order_by('subject__code'), 'page_title': 'CO-PO attainment'})


# --- rules and outcomes (college admin) ------------------------------------------------------------------------------

@teachers
@iqac.require_admin_or_member  # the IQAC owns attainment targets (docs/IQAC_ACCEPTANCE.md, Q4)
def obe_rules(request, regulation_id):
    regulation = get_object_or_404(Regulation, pk=regulation_id)
    current = rule_for(regulation.pk)
    po_row = RegulationOutcomes.objects.filter(regulation=regulation).first() or RegulationOutcomes(regulation=regulation)
    initial = {f: getattr(current, f) for f in RuleForm.Meta.fields}
    form = RuleForm(request.POST or None, initial=initial, prefix='rule')
    po_form = POSetForm(request.POST or None, instance=po_row, prefix='po')
    if request.method == 'POST' and form.is_valid() and po_form.is_valid():
        with transaction.atomic():
            if po_form.has_changed():
                po_form.save()
            if form.has_changed() or current.pk is None:
                rule = form.save(commit=False)
                rule.regulation, rule.created_by = regulation, request.user
                rule.version = current.version + 1
                rule.full_clean()
                rule.save()
        messages.success(request, 'Saved. Attainment pages now use the new rule.')
        return redirect('obe_rules', regulation_id=regulation.pk)
    history = AttainmentRule.objects.filter(regulation=regulation).order_by('-version').select_related('created_by')
    return render(request, 'obe/rules.html', {'regulation': regulation, 'form': form, 'po_form': po_form, 'current': current,
                                              'history': history, 'page_title': 'Attainment rule: %s' % regulation})


@admin_only
def obe_psos(request, programme_id):
    programme = get_object_or_404(Programme, pk=programme_id)
    psos = ProgrammeOutcome.objects.filter(programme=programme, kind=ProgrammeOutcome.PSO)
    form = PSOForm(request.POST or None)
    if request.method == 'POST':
        if psos.count() >= MAX_PSOS:
            messages.error(request, 'A programme has at most %d PSOs.' % MAX_PSOS)
        elif form.is_valid():
            if psos.filter(code__iexact=form.cleaned_data['code']).exists():
                form.add_error('code', 'This programme already has this PSO code.')
            else:
                pso = form.save(commit=False)
                pso.programme, pso.kind, pso.order = programme, ProgrammeOutcome.PSO, psos.count() + 1
                pso.save()
                messages.success(request, 'PSO added.')
                return redirect('obe_psos', programme_id=programme.pk)
    return render(request, 'obe/psos.html', {'programme': programme, 'psos': psos, 'form': form, 'warn': psos.count() > PSO_WARN,
                                             'page_title': 'PSOs: %s' % programme.code})


@admin_only
@require_POST
def obe_pso_delete(request, pk):
    pso = get_object_or_404(ProgrammeOutcome, pk=pk, kind=ProgrammeOutcome.PSO)
    try:
        pso.delete()
        messages.success(request, 'PSO removed.')
    except ProtectedError:
        messages.error(request, 'This PSO is used in a CO-PO map: remove it from the map first.')
    return redirect('obe_psos', programme_id=pso.programme_id)


@readers
def obe_subject(request, subject_id):
    subject = get_object_or_404(Subject.objects.select_related('programme', 'regulation'), pk=subject_id)
    editable = _can_edit_subject(request, subject)
    if request.user.user_type == STAFF and not editable \
            and not SubjectOffering.objects.filter(subject=subject, faculty__admin=request.user).exists():
        raise PermissionDenied('You do not teach this subject.')
    cos = list(CourseOutcome.objects.filter(subject=subject))
    outcomes = list(outcomes_for(subject.programme_id, subject.regulation_id))
    form = COForm(request.POST or None, prefix='co') if editable else None
    if request.method == 'POST':
        if not editable:
            raise PermissionDenied('Only the college admin or the head of department edits COs and the CO-PO map.')
        if 'save_map' in request.POST:
            return _save_map(request, subject, cos, outcomes)
        if form.is_valid():
            if any(c.code.lower() == form.cleaned_data['code'].lower() for c in cos):
                form.add_error('code', 'This subject already has this CO code.')
            else:
                co = form.save(commit=False)
                co.subject, co.order = subject, len(cos) + 1
                co.save()
                messages.success(request, 'CO added.')
                return redirect('obe_subject', subject_id=subject.pk)
    mapping = {(m.course_outcome_id, m.outcome_id): m.strength for m in CoPoMap.objects.filter(course_outcome__subject=subject)}
    matrix = [(co, [(o, mapping.get((co.pk, o.pk))) for o in outcomes]) for co in cos]
    return render(request, 'obe/subject.html', {'subject': subject, 'cos': cos, 'outcomes': outcomes, 'matrix': matrix,
                                                'form': form, 'editable': editable, 'too_many': len(cos) > CO_WARN,
                                                'page_title': 'COs and CO-PO map: %s' % subject.code})


def _save_map(request, subject, cos, outcomes):
    valid = {o.pk for o in outcomes}
    wanted, errors = {}, []
    for co in cos:
        for o in outcomes:
            raw = (request.POST.get('m_%d_%d' % (co.pk, o.pk)) or '').strip()
            if raw in ('', '-'):
                continue
            if raw not in ('1', '2', '3') or o.pk not in valid:
                errors.append('%s / %s' % (co.code, o.code))
                continue
            wanted[(co.pk, o.pk)] = int(raw)
    # a posted key for an outcome outside this subject's set is refused, never stored
    for key in request.POST:
        if key.startswith('m_'):
            parts = key.split('_')
            if len(parts) != 3 or not all(p.isdigit() for p in parts[1:]) or int(parts[2]) not in valid \
                    or int(parts[1]) not in {c.pk for c in cos}:
                if request.POST[key].strip() not in ('', '-'):
                    errors.append(key)
    if errors:
        messages.error(request, 'Use 1, 2, 3 or leave empty. Not saved: %s' % ', '.join(errors[:5]))
        return redirect('obe_subject', subject_id=subject.pk)
    with transaction.atomic():
        current = {(m.course_outcome_id, m.outcome_id): m for m in CoPoMap.objects.filter(course_outcome__subject=subject)}
        for key, row in current.items():
            if key not in wanted:
                row.delete()
            elif row.strength != wanted[key]:
                row.strength = wanted[key]
                row.save()
        for (co, o), strength in wanted.items():
            if (co, o) not in current:
                CoPoMap.objects.create(course_outcome_id=co, outcome_id=o, strength=strength)
    messages.success(request, 'CO-PO map saved.')
    return redirect('obe_subject', subject_id=subject.pk)


@teachers
@require_POST
def obe_co_delete(request, pk):
    co = get_object_or_404(CourseOutcome.objects.select_related('subject'), pk=pk)
    if not _can_edit_subject(request, co.subject):
        raise PermissionDenied('Only the college admin or the head of department removes COs.')
    try:
        co.delete()
        messages.success(request, 'CO removed.')
    except ProtectedError:
        messages.error(request, 'Questions are tagged with this CO: change their tags first.')
    return redirect('obe_subject', subject_id=co.subject_id)


# --- offering: assessments and attainment -------------------------------------------------------------------------------

@readers
@require_GET
def obe_offering(request, offering_id):
    offering = _offering(request, offering_id)
    data = services.offering_attainment(offering)
    assessments = offering.assessments.annotate(n=Count('questions'))
    co_rows = [(co, data['results'][co.pk]) for co in data['cos']]
    po_row = [(o, data['values'].get(o.pk)) for o in data['outcomes']]
    matrix = [(co, [data['mapping'].get((co.pk, o.pk)) for o in data['outcomes']]) for co in data['cos']]
    return render(request, 'obe/offering.html', {
        'offering': offering, 'data': data, 'assessments': assessments, 'co_rows': co_rows, 'po_row': po_row, 'matrix': matrix,
        'can_write': request.user.user_type == COLLEGE_ADMIN or (request.user.user_type == STAFF and _own(request, offering)), 'snapshots': offering.attainment_snapshots.select_related('created_by')[:10],
        'page_title': 'CO-PO: %s %s' % (offering.subject.code, offering.section)})


@teachers
@require_POST
def obe_snapshot(request, offering_id):
    offering = _offering(request, offering_id, write=True)
    snap = services.save_snapshot(offering, request.user)
    messages.success(request, 'Snapshot saved (rule v%s).' % snap.rule_version)
    return redirect('obe_offering', offering_id=offering.pk)


@readers
@require_GET
def obe_offering_export(request, offering_id):
    offering = _offering(request, offering_id)
    data = services.offering_attainment(offering)
    wb = Workbook()
    ws = wb.active
    ws.title = 'CO attainment'
    ws.append([safe_cell('%s %s, %s, section %s' % (offering.subject.code, offering.subject.name, offering.term, offering.section))])
    ws.append(['Rule v%s' % data['rule'].version, data['rule'].get_target_mode_display(), 'threshold %s%%' % data['rule'].threshold_pct])
    ws.append(['CO', 'Statement', 'Students counted', 'Students attaining', '% attaining', 'Level'])
    for co in data['cos']:
        r = data['results'][co.pk]
        ws.append([co.code, safe_cell(co.statement), r.counted, r.attained, float(r.percent) if r.percent is not None else None, r.level])
    ws2 = wb.create_sheet('CO-PO matrix')
    ws2.append(['CO'] + [o.code for o in data['outcomes']])
    for co in data['cos']:
        ws2.append([co.code] + [data['mapping'].get((co.pk, o.pk)) or '-' for o in data['outcomes']])
    ws2.append(['Course value'] + [float(data['values'][o.pk]) if o.pk in data['values'] else '-' for o in data['outcomes']])
    out = io.BytesIO()
    wb.save(out)
    log_export('obe_offering', '%s %s' % (offering.subject.code, offering.section))
    response = HttpResponse(out.getvalue(), content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="co-attainment-%s.xlsx"' % offering.pk
    return response


@teachers
def obe_assessment_new(request, offering_id):
    offering = _offering(request, offering_id, write=True)
    form = AssessmentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if offering.assessments.filter(name__iexact=form.cleaned_data['name']).exists():
            form.add_error('name', 'This offering already has an assessment with this name.')
        else:
            a = form.save(commit=False)
            a.offering, a.created_by = offering, request.user
            a.save()
            return redirect('obe_assessment', pk=a.pk)
    return render(request, 'obe/form.html', {'form': form, 'page_title': 'New assessment: %s %s' % (offering.subject.code, offering.section),
                                             'back': ('obe_offering', offering.pk)})


@teachers
def obe_assessment(request, pk):
    assessment = _assessment(request, pk)
    offering = assessment.offering
    cos = list(CourseOutcome.objects.filter(subject_id=offering.subject_id))
    editing = None
    if request.GET.get('q') or request.POST.get('question'):
        editing = get_object_or_404(Question, pk=request.GET.get('q') or request.POST.get('question'), assessment=assessment)
    form = QuestionForm(request.POST or None, instance=editing, cos=cos)
    if request.method == 'POST':
        if assessment.locked:
            raise PermissionDenied('This assessment is locked.')
        if form.is_valid():
            label = form.cleaned_data['label']
            if assessment.questions.filter(label__iexact=label).exclude(pk=getattr(editing, 'pk', None)).exists():
                form.add_error('label', 'This label is already used in this assessment.')
            else:
                _save_question(form, assessment, editing)
                messages.success(request, 'Question saved.')
                return redirect('obe_assessment', pk=assessment.pk)
    questions = list(assessment.questions.prefetch_related('co_shares__course_outcome'))
    return render(request, 'obe/assessment.html', {
        'assessment': assessment, 'offering': offering, 'questions': questions, 'form': form, 'editing': editing, 'cos': cos,
        'total': sum(q.max_marks for q in questions), 'is_admin': request.user.user_type == COLLEGE_ADMIN,
        'page_title': '%s: %s %s' % (assessment.name, offering.subject.code, offering.section)})


@transaction.atomic
def _save_question(form, assessment, editing):
    question = form.save(commit=False)
    question.assessment = assessment
    if editing is None:
        question.order = assessment.questions.count() + 1
    question.save()
    current = {s.course_outcome_id: s for s in question.co_shares.all()}
    for co, share in form.shares.items():
        row = current.pop(co, None)
        if row is None:
            row = QuestionCO(question=question, course_outcome_id=co, share=share)
            row.full_clean()
            row.save()
        elif row.share != share:
            row.share = share
            row.save()
    for row in current.values():
        row.delete()


@teachers
@require_POST
def obe_question_delete(request, pk):
    question = get_object_or_404(Question, pk=pk)
    assessment = _assessment(request, question.assessment_id)
    if assessment.locked:
        raise PermissionDenied('This assessment is locked.')
    if question.marks.exists():
        messages.error(request, 'Marks are entered for this question: clear them first.')
    else:
        question.delete()
        messages.success(request, 'Question removed.')
    return redirect('obe_assessment', pk=assessment.pk)


@teachers
def obe_marks(request, pk):
    assessment = _assessment(request, pk)
    offering = assessment.offering
    questions = list(assessment.questions.all())
    students = list(Student.objects.filter(pk__in=services.active_students(offering)).select_related('admin')
                    .order_by('roll_number', 'admin__last_name'))
    is_admin = request.user.user_type == COLLEGE_ADMIN
    if assessment.locked and not is_admin and request.method == 'POST':
        raise PermissionDenied('This assessment is locked.')
    reason_form = ReasonForm(request.POST or None) if assessment.locked else None
    existing = {(m.student_id, m.question_id): m for m in Mark.objects.filter(question__assessment=assessment)}
    errors, entries = {}, {}
    if request.method == 'POST':
        for s in students:
            for q in questions:
                value, error = services.parse_mark(request.POST.get('m_%d_%d' % (s.pk, q.pk)), q.max_marks)
                if error:
                    errors[(s.pk, q.pk)] = error
                else:
                    entries[(s.pk, q.pk)] = value
        if reason_form is not None and not reason_form.is_valid():
            errors['reason'] = 'reason'
        if not errors:
            changed = services.save_marks(assessment, entries, request.user,
                                          reason=reason_form.cleaned_data['reason'] if reason_form else '')
            messages.success(request, '%d mark(s) saved.' % changed)
            return redirect('obe_marks', pk=assessment.pk)
        messages.error(request, 'Nothing saved: %d cell(s) need fixing (marked in red).' % len([k for k in errors if k != 'reason']))

    def shown(s, q):
        if request.method == 'POST':
            return request.POST.get('m_%d_%d' % (s.pk, q.pk), '')
        m = existing.get((s.pk, q.pk))
        if m is None:
            return ''
        return 'AB' if m.absent else ('' if m.marks is None else format(m.marks.normalize(), 'f'))
    rows = [(s, [(q, shown(s, q), errors.get((s.pk, q.pk))) for q in questions]) for s in students]
    return render(request, 'obe/marks.html', {
        'assessment': assessment, 'offering': offering, 'questions': questions, 'rows': rows, 'reason_form': reason_form,
        'read_only': assessment.locked and not is_admin, 'changes': assessment.changes.select_related('changed_by')[:10],
        'page_title': 'Marks: %s, %s %s' % (assessment.name, offering.subject.code, offering.section)})


@teachers
@require_POST
def obe_lock(request, pk):
    assessment = _assessment(request, pk)
    if not assessment.questions.exists():
        messages.error(request, 'Add questions before locking.')
    else:
        services.lock(assessment, request.user)
        messages.success(request, 'Locked. Only the college admin can change marks now, with a reason.')
    return redirect('obe_assessment', pk=assessment.pk)


@admin_only
@require_POST
def obe_unlock(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk)
    services.unlock(assessment)
    messages.success(request, 'Unlocked: the teacher can edit it again.')
    return redirect('obe_assessment', pk=assessment.pk)


# --- batch (programme) attainment -------------------------------------------------------------------------------------

def _batch(request, batch_id):
    """Admin, Management and IQAC members: any batch. A head of department: the department's batches only."""
    batch = get_object_or_404(Batch.objects.select_related('programme', 'regulation'), pk=batch_id)
    if request.user.user_type == STAFF and not (iqac.is_member(request.user) or _in_my_department(request, batch.programme_id)):
        raise PermissionDenied('Batch attainment is for the college admin, Management and the head of department.')
    return batch


@readers
@require_GET
def obe_batch(request, batch_id):
    batch = _batch(request, batch_id)
    data = services.batch_attainment(batch)
    rows = [(offering, [values.get(o.pk) for o in data['outcomes']]) for offering, values in data['rows']]
    direct = [(o, data['direct'].get(o.pk)) for o in data['outcomes']]
    return render(request, 'obe/batch.html', {'batch': batch, 'data': data, 'rows': rows, 'direct': direct,
                                              'page_title': 'PO attainment: %s' % batch})


@readers
@require_GET
def obe_batch_export(request, batch_id):
    batch = _batch(request, batch_id)
    data = services.batch_attainment(batch)
    wb = Workbook()
    ws = wb.active
    ws.title = 'PO attainment'
    ws.append([safe_cell('Direct PO/PSO attainment: %s (rule v%s, target %s)' % (batch, data['rule'].version, data['rule'].po_target))])
    ws.append(['Course', 'Section', 'Term'] + [o.code for o in data['outcomes']])
    for offering, values in data['rows']:
        ws.append([safe_cell('%s %s' % (offering.subject.code, offering.subject.name)), safe_cell(str(offering.section)),
                   safe_cell(str(offering.term))] + [float(values[o.pk]) if o.pk in values else '-' for o in data['outcomes']])
    ws.append(['Direct attainment', '', ''] + [float(data['direct'][o.pk]) if o.pk in data['direct'] else '-' for o in data['outcomes']])
    out = io.BytesIO()
    wb.save(out)
    log_export('obe_batch', str(batch))
    response = HttpResponse(out.getvalue(), content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="po-attainment-%s.xlsx"' % batch.pk
    return response

