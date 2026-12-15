from django.contrib import messages
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from academics.models import AcademicTerm, Enrolment
from main_app.access import COLLEGE_ADMIN, MANAGEMENT, STAFF, STUDENT, role_required
from main_app.models import Student

from .forms import ClassroomForm, TimetableSlotForm
from .models import Classroom, TimetableSlot

admin_only = role_required(COLLEGE_ADMIN, strict=True)
view_roles = role_required(COLLEGE_ADMIN, STAFF, STUDENT, MANAGEMENT, strict=True)


def _selected_term(request, terms):
    requested = request.GET.get('term')
    if requested:
        try:
            return terms.filter(pk=requested).first()
        except (TypeError, ValueError):
            return None
    today = timezone.localdate()
    return terms.filter(start_date__lte=today, end_date__gte=today).first() or terms.first()


@view_roles
def timetable_home(request):
    terms = AcademicTerm.objects.order_by('-start_date')
    term = _selected_term(request, terms)
    slots = TimetableSlot.objects.select_related(
        'offering__subject', 'offering__section__batch__programme', 'offering__faculty__admin', 'offering__term', 'room'
    )
    if term:
        slots = slots.filter(offering__term=term)
    else:
        slots = slots.none()

    if request.user.user_type == STAFF:
        slots = slots.filter(offering__faculty__admin=request.user)
    elif request.user.user_type == STUDENT:
        student = get_object_or_404(Student, admin=request.user)
        enrolled_offerings = Enrolment.objects.filter(student=student, status=Enrolment.ACTIVE).values('offering_id')
        slots = slots.filter(offering__section_id=student.section_id) | slots.filter(offering_id__in=enrolled_offerings)
        slots = slots.distinct()

    by_day = {day: [] for day, _ in TimetableSlot.WEEKDAYS}
    for slot in slots:
        by_day[slot.weekday].append(slot)
    days = [{'value': value, 'label': label, 'slots': by_day[value]} for value, label in TimetableSlot.WEEKDAYS]
    return render(request, 'timetable/home.html', {
        'days': days, 'terms': terms, 'selected_term': term, 'page_title': 'Weekly timetable',
    })


@admin_only
def timetable_manage(request):
    form = TimetableSlotForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Timetable entry added.')
            return redirect('timetable_manage')
        messages.error(request, 'Please fix the highlighted timetable details.')
    slots = TimetableSlot.objects.select_related(
        'offering__subject', 'offering__section__batch__programme', 'offering__faculty__admin', 'offering__term', 'room'
    )
    return render(request, 'timetable/manage.html', {
        'form': form, 'slots': slots, 'page_title': 'Manage timetable',
    })


@admin_only
def timetable_edit(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    form = TimetableSlotForm(request.POST or None, instance=slot)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Timetable entry updated.')
            return redirect('timetable_manage')
        messages.error(request, 'Please fix the highlighted timetable details.')
    return render(request, 'timetable/edit_slot.html', {
        'form': form, 'slot': slot, 'page_title': 'Edit timetable entry',
    })


@admin_only
@require_POST
def timetable_delete(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    slot.delete()
    messages.success(request, 'Timetable entry removed.')
    return redirect('timetable_manage')


@admin_only
def classroom_manage(request):
    form = ClassroomForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Room added.')
            return redirect('classroom_manage')
        messages.error(request, 'Please fix the highlighted room details.')
    return render(request, 'timetable/rooms.html', {
        'form': form, 'rooms': Classroom.objects.all(), 'page_title': 'Rooms and resources',
        'form_title': 'Add a room', 'submit_label': 'Add room',
    })


@admin_only
def classroom_edit(request, pk):
    room = get_object_or_404(Classroom, pk=pk)
    form = ClassroomForm(request.POST or None, instance=room)
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, 'Room updated.')
            return redirect('classroom_manage')
        messages.error(request, 'Please fix the highlighted room details.')
    return render(request, 'timetable/rooms.html', {
        'form': form, 'rooms': Classroom.objects.all(), 'page_title': 'Edit room',
        'form_title': f'Edit {room.name}', 'submit_label': 'Save room', 'editing': True,
    })


@admin_only
@require_POST
def classroom_delete(request, pk):
    room = get_object_or_404(Classroom, pk=pk)
    try:
        room.delete()
        messages.success(request, 'Room removed.')
    except ProtectedError:
        messages.error(request, 'This room is assigned to a timetable entry. Remove or reassign those entries first.')
    return redirect('classroom_manage')
