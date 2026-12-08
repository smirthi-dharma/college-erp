"""The college admin invites people who never set a password (docs/INVITATIONS_ACCEPTANCE.md)."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main_app.access import COLLEGE_ADMIN, role_required
from main_app.models import CustomUser

from . import services
from .forms import SendForm

admin_only = role_required(COLLEGE_ADMIN, strict=True)


@admin_only
def home(request):
    from colleges import caps
    counts = CustomUser.objects.filter(is_active=True).values('user_type').annotate(
        total=Count('pk'), waiting=Count('pk', filter=services.NO_PASSWORD))
    by_role = {row['user_type']: row for row in counts}
    groups = []
    for key, label in services.GROUPS:
        row = by_role.get(services.ROLE_OF[key], {'total': 0, 'waiting': 0})
        groups.append((key, label, row['total'], row['total'] - row['waiting'], row['waiting']))
    form = SendForm(request.GET or None)
    people = services.with_history(services.without_password().exclude(user_type__in=(CustomUser.COLLEGE_ADMIN, CustomUser.HEAD_OF_DEPARTMENT)))
    if form.is_valid():
        people = people.filter(pk__in=services.group_members(form.cleaned_data['group'], getattr(form.cleaned_data['section'], 'pk', None)))
    page = Paginator(people.select_related('student__section').order_by('user_type', 'last_name', 'first_name', 'pk'), 50).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    used, cap = caps.usage()
    return render(request, 'invitations/home.html', {
        'groups': groups, 'form': form, 'page': page, 'querystring': params.urlencode(), 'gap_hours': int(services.GAP.total_seconds() // 3600),
        'max_per_person': services.MAX_PER_PERSON, 'used': used, 'cap': cap,
        'page_title': 'Login invitations'})


def _report(request, queued, sent, failed, who):
    if queued:
        messages.success(request, '%d invitation%s on the way to %s.' % (queued, '' if queued == 1 else 's', who))
    if sent:
        messages.success(request, '%d invitation%s sent to %s.' % (sent, '' if sent == 1 else 's', who))
    if failed:
        messages.error(request, '%d invitation%s could not be sent (see the list); try again later.' % (failed, '' if failed == 1 else 's'))


@admin_only
@require_POST
def send(request):
    form = SendForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Choose who to invite.')
        return redirect('invitations_home')
    group, section = form.cleaned_data['group'], form.cleaned_data['section']
    members = services.group_members(group, getattr(section, 'pk', None))
    allowed = list(services.may_invite(members).order_by('pk').values_list('pk', flat=True))
    label = dict(services.GROUPS)[group] + (' of %s' % section if section else '')
    try:
        queued, sent, failed = services.queue(request, allowed, label)
    except services.QueueDown:
        messages.error(request, 'The background sender is not running, so nothing was sent. Invite one section at a time '
                                '(up to %d people), or ask us to check the server.' % services.INLINE_MAX)
        return redirect('invitations_home')
    _report(request, queued, sent, failed, label.lower())
    skipped = members.count() - len(allowed[:services.MAX_PER_CLICK])
    if skipped:
        messages.info(request, '%d not sent: invited in the last %d hours, already invited %d times, or more than %d in one go.'
                      % (skipped, services.GAP.total_seconds() // 3600, services.MAX_PER_PERSON, services.MAX_PER_CLICK))
    if not allowed and not skipped:
        messages.info(request, 'Everyone in %s has set a password already.' % label.lower())
    return redirect('invitations_home')


@admin_only
@require_POST
def send_one(request, pk):
    person = get_object_or_404(services.without_password().exclude(user_type__in=(CustomUser.COLLEGE_ADMIN, CustomUser.HEAD_OF_DEPARTMENT)), pk=pk)
    if not services.may_invite(CustomUser.objects.filter(pk=person.pk)).exists():
        messages.error(request, '%s was invited in the last %d hours or %d times already.' % (person.email, services.GAP.total_seconds() // 3600, services.MAX_PER_PERSON))
    else:
        _report(request, *services.queue(request, [person.pk], person.email), person.email)
    return redirect(request.POST.get('next') if (request.POST.get('next') or '').startswith('/invitations/') else 'invitations_home')
