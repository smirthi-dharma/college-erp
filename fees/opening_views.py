"""Opening balances pages (college admin only): template, upload, preview, confirm, roll back. Same flow as bulk import."""
import datetime
import secrets
import time

from django import forms
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from bulk_import import parsing
from bulk_import.services import error_sheet
from main_app.access import COLLEGE_ADMIN, role_required

from . import opening
from .models import OpeningImport

admin_only = role_required(COLLEGE_ADMIN, strict=True)
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
SESSION_KEY = 'fees_opening_preview'
PREVIEW_SECONDS = 30 * 60


class UploadForm(forms.Form):
    file = forms.FileField(label='Excel file (.xlsx)')
    due_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
                               help_text='When these old dues are (or were) due.')
    charges_fine = forms.BooleanField(required=False, label="Charge the structure's late fine on them after the due date")


def _plan_from(pending):
    return opening.validate(pending['headers'], [(n, v) for n, v in pending['rows']])


@admin_only
def opening_home(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    context = {'form': form, 'imports': OpeningImport.objects.select_related('imported_by', 'rolled_back_by')[:50],
               'max_rows': parsing.MAX_ROWS, 'page_title': 'Opening balances'}
    if request.method != 'POST':
        return render(request, 'fees/opening.html', context)
    request.session.pop(SESSION_KEY, None)
    if not form.is_valid():
        return render(request, 'fees/opening.html', context, status=400)
    uploaded = form.cleaned_data['file']
    try:
        sha = parsing.sha256_of(uploaded)
        headers, rows = parsing.read_workbook(uploaded)
    except parsing.FileRejected as exc:
        messages.error(request, str(exc))
        return render(request, 'fees/opening.html', context, status=400)
    plan = opening.validate(headers, rows)
    token = secrets.token_urlsafe(24)
    request.session[SESSION_KEY] = {
        'token': token, 'sha': sha, 'file_name': uploaded.name, 'at': time.time(), 'headers': headers,
        'rows': [[n, v] for n, v in rows] if plan.ok else [], 'problems': [list(p) for p in plan.problems],
        'due_date': form.cleaned_data['due_date'].isoformat(), 'charges_fine': form.cleaned_data['charges_fine']}
    duplicate = OpeningImport.objects.filter(file_sha256=sha, status=OpeningImport.APPLIED).first()
    return render(request, 'fees/opening_preview.html', {
        'plan': plan, 'token': token, 'file_name': uploaded.name, 'duplicate': duplicate, 'problems': plan.problems[:100],
        'more_problems': max(0, len(plan.problems) - 100), 'by_structure': opening.per_structure(plan) if plan.ok else [],
        'due_date': form.cleaned_data['due_date'], 'charges_fine': form.cleaned_data['charges_fine'],
        'page_title': 'Opening balances: check before importing'})


@admin_only
@require_POST
def opening_confirm(request):
    pending = request.session.pop(SESSION_KEY, None)  # taken out first: a second click finds nothing
    if (not pending or not secrets.compare_digest(pending['token'], request.POST.get('token', ''))
            or time.time() - pending['at'] > PREVIEW_SECONDS or pending['problems']):
        messages.error(request, 'That preview has expired or was already used. Upload the file again.')
        return redirect('fees_opening')
    plan = _plan_from(pending)  # the data may have changed since the preview
    if not plan.ok:
        messages.error(request, 'The data changed since the preview, so nothing was imported. Upload the file again.')
        return redirect('fees_opening')
    batch = opening.apply(plan, pending['file_name'], pending['sha'], datetime.date.fromisoformat(pending['due_date']),
                          pending['charges_fine'], request.user)
    messages.success(request, 'Imported %d opening balance(s) for %d student(s).' % (batch.rows, plan.students))
    return redirect('fees_opening')


@admin_only
@require_GET
def opening_errors(request):
    pending = request.session.get(SESSION_KEY)
    if not pending:
        raise Http404('No preview to download')
    response = HttpResponse(error_sheet([tuple(p) for p in pending['problems']]), content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="opening_balance_problems.xlsx"'
    return response


@admin_only
@require_GET
def opening_template(request):
    response = HttpResponse(opening.template_workbook(), content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="opening_balances_template.xlsx"'
    return response


@admin_only
@require_POST
def opening_rollback(request, pk):
    reasons = opening.rollback(get_object_or_404(OpeningImport, pk=pk), request.user)
    if reasons:
        messages.error(request, 'Cannot roll back: ' + '; '.join(reasons) + '.')
    else:
        messages.success(request, 'Rolled back: those opening balances are no longer due.')
    return redirect('fees_opening')
