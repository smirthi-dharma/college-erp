"""The NAAC data pack page and download (docs/NAAC_ACCEPTANCE.md). Admin and Management look; only the admin types figures."""
from django.contrib import messages
from django.db import connection
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from audit_trail.export import log_export
from iqac.services import admin_or_member, require_admin_or_member
from main_app.access import COLLEGE_ADMIN, MANAGEMENT, STAFF, role_required

from . import frameworks, services, workbook
from .forms import FiguresForm

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
# A teacher passes only as an IQAC member (docs/IQAC_ACCEPTANCE.md, Q2): look, download and type the figures, like the admin.
can_look = role_required(COLLEGE_ADMIN, MANAGEMENT, STAFF, strict=True)
can_type = role_required(COLLEGE_ADMIN, STAFF, strict=True)


def _year(request, choices):
    """?year=2025 picks the year; an unknown year is refused, not guessed. Default: the newest year."""
    asked = request.GET.get('year') or request.POST.get('year')
    if not asked:
        return choices[0]
    year = next((y for y in choices if str(y.first) == asked), None)
    if year is None:
        raise Http404('That academic year is not in this college\'s terms.')
    return year


def _page(request, year, choices, form, status=200):
    facts = services.facts(year)
    return render(request, 'naac/home.html', {
        'page_title': 'NAAC data pack', 'year': year, 'years': choices, 'framework': frameworks.CURRENT,
        'summary': frameworks.summary(facts), 'form': form, 'can_type': admin_or_member(request.user),
    }, status=status)


@can_look
@require_admin_or_member
@require_GET
def naac_home(request):
    choices = services.years(timezone.localdate())
    year = _year(request, choices)
    return _page(request, year, choices, FiguresForm(initial=FiguresForm.initial_for(services.figures(year))))


@can_type
@require_admin_or_member
@require_POST
def naac_figures(request):
    choices = services.years(timezone.localdate())
    year = _year(request, choices)
    form = FiguresForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Nothing was saved: please correct the figures marked below.')
        return _page(request, year, choices, form, status=400)
    changed = services.save_figures(year, form.values(), request.user)
    messages.success(request, 'Saved %d figure(s) for %s.' % (changed, year.label) if changed else 'Nothing changed.')
    return redirect('%s?year=%d' % (request.path.replace('figures/', ''), year.first))


@can_look
@require_admin_or_member
@require_GET
def naac_export(request):
    choices = services.years(timezone.localdate())
    year = _year(request, choices)
    content = workbook.build(year, connection.tenant.name)
    log_export('naac.DataPack', 'NAAC data pack %s' % year.label, {'year': [None, year.label]})
    response = HttpResponse(content, content_type=XLSX)
    response['Content-Disposition'] = 'attachment; filename="naac_data_pack_%s.xlsx"' % year.label
    return response
