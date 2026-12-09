"""The head of department's page (docs/HOD_ACCEPTANCE.md, H4): today's attendance, shortage and on-duty for their department."""
from collections import Counter, defaultdict

from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from attendance import services as attendance
from dashboard import services as dashboard
from main_app.access import STAFF, role_required
from main_app.models import Attendance, AttendanceReport

from . import hod


def require_head(request):
    department = hod.department_of(request.user)
    if department is None:
        raise PermissionDenied('Only the head of a department opens this page.')
    return department


@role_required(STAFF, strict=True)
@require_GET
def department_home(request):
    department = require_head(request)
    today = timezone.localdate()
    term = dashboard.default_term(dashboard.terms(), today)
    offerings = list(hod.offerings(department).filter(term=term).select_related('subject', 'section__batch__programme', 'faculty__admin')
                     .annotate(assessments_n=Count('assessments', distinct=True), cos_n=Count('subject__course_outcomes', distinct=True))
                     .order_by('section__batch__programme__code', 'section__batch__start_year', 'section__name', 'subject__code'))
    marked = set(Attendance.objects.filter(date=today, offering__in=[o.pk for o in offerings]).values_list('offering_id', flat=True))
    students = hod.students(department)
    summaries = attendance.summarize(students.select_related('section'), term=term)
    shortage_by_section, warning_by_section = Counter(), Counter()
    section_of = dict(students.values_list('pk', 'section_id'))
    for pk, summary in summaries.items():
        statuses = {e.status for e in summary.entries}
        if attendance.SHORTAGE in statuses:
            shortage_by_section[section_of.get(pk)] += 1
        elif attendance.WARNING in statuses:
            warning_by_section[section_of.get(pk)] += 1
    by_section = defaultdict(list)
    for o in offerings:
        by_section[o.section].append(o)
    students_by_section = Counter(students.values_list('section_id', flat=True))
    rows = [{'section': section, 'students': students_by_section[section.pk], 'classes': len(items),
             'marked': sum(1 for o in items if o.pk in marked),
             'not_marked': [o for o in items if o.pk not in marked],
             'shortage': shortage_by_section[section.pk], 'warning': warning_by_section[section.pk]}
            for section, items in by_section.items()]
    onduty = AttendanceReport.objects.filter(status=attendance.ON_DUTY, needs_review=True,
                                             attendance__offering__in=hod.offerings(department)).count()
    return render(request, 'academics/department.html', {
        'department': department, 'term': term, 'today': today, 'rows': rows, 'offerings': offerings, 'marked': marked,
        'onduty': onduty, 'shortage_total': sum(shortage_by_section.values()), 'page_title': 'My department: %s' % department.name})
