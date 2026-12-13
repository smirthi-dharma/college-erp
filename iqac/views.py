"""The college admin names the IQAC members (docs/IQAC_ACCEPTANCE.md, Q1)."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from main_app.access import COLLEGE_ADMIN, role_required

from . import services


@role_required(COLLEGE_ADMIN, strict=True)
@require_http_methods(['GET', 'POST'])
def iqac_members(request):
    teachers = list(services.teachers().order_by('department__name', 'admin__last_name', 'admin__first_name'))
    if request.method == 'POST':
        ids = set()
        for value in request.POST.getlist('member'):
            if value.isdigit():
                ids.add(int(value))
        changed = services.set_members(ids)  # ids of anything but an active teacher are ignored
        messages.success(request, 'IQAC members saved (%d change(s)).' % changed if changed else 'Nothing changed.')
        return redirect('iqac_members')
    return render(request, 'iqac/members.html', {'page_title': 'IQAC members', 'teachers': teachers})
