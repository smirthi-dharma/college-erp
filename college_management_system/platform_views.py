"""Platform admin pages for onboarding colleges (docs/ONBOARDING_ACCEPTANCE.md). Reached only through
PlatformAdminSite.get_urls, wrapped in admin_view: listed e-mail + superuser + authenticator code, like the rest of the admin."""
from django import forms
from django.contrib import messages
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse

from colleges import onboarding
from colleges.models import College


class OnboardForm(forms.Form):
    name = forms.CharField(label='College name', max_length=200)
    code = forms.CharField(label='Short code', max_length=30,
                           help_text='Lowercase letters and digits; becomes the web address <code>.%s')
    first_name = forms.CharField(label="First admin's first name", max_length=150)
    last_name = forms.CharField(label="First admin's last name", max_length=150)
    email = forms.EmailField(label="First admin's e-mail")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].help_text %= onboarding.settings.COLLEGE_BASE_DOMAIN

    def clean(self):
        data = super().clean()
        for field, message in onboarding.check(data.get('name'), (data.get('code') or '').strip(), data.get('email')).items():
            if field in self.fields and field not in self.errors:
                self.add_error(field, message)
        return data


class PauseForm(forms.Form):
    reason = forms.CharField(max_length=300)


def _context(site, request, title, **extra):
    return dict(site.each_context(request), title=title, **extra)


def colleges(site, request):
    rows = [(c, c.get_primary_domain()) for c in College.objects.exclude(schema_name='public').order_by('name')]
    return TemplateResponse(request, 'platform/colleges.html', _context(site, request, 'Colleges', rows=rows, pause_form=PauseForm()))


def onboard(site, request):
    form = OnboardForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        college, url = onboarding.create(request, d['name'], d['code'].strip(), d['first_name'], d['last_name'], d['email'])
        return TemplateResponse(request, 'platform/onboarded.html', _context(site, request, 'College created', college=college,
                                                                             domain=college.get_primary_domain(), url=url,
                                                                             email=d['email'].strip().lower()))
    return TemplateResponse(request, 'platform/onboard.html', _context(site, request, 'Onboard a college', form=form))


def new_link(site, request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    college = get_object_or_404(College.objects.exclude(schema_name='public'), pk=pk)
    url = onboarding.new_link(request, college)
    if url is None:
        messages.error(request, 'This college has no college admin.')
        return redirect('admin:platform_colleges')
    return TemplateResponse(request, 'platform/onboarded.html', _context(site, request, 'New set-password link', college=college,
                                                                         domain=college.get_primary_domain(), url=url,
                                                                         email=onboarding.first_admin(college).email, again=True))


def pause(site, request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    college = get_object_or_404(College.objects.exclude(schema_name='public'), pk=pk)
    form = PauseForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Give a reason for pausing.')
    elif college.schema_name == request.tenant.schema_name:
        messages.error(request, 'You cannot pause the college you are signed in to.')
    else:
        onboarding.pause(request, college, form.cleaned_data['reason'])
        messages.success(request, '%s is paused.' % college.name)
    return redirect('admin:platform_colleges')


def resume(site, request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    college = get_object_or_404(College.objects.exclude(schema_name='public'), pk=pk)
    onboarding.resume(request, college)
    messages.success(request, '%s is active again.' % college.name)
    return redirect('admin:platform_colleges')
