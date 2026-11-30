"""Which students' fees to remind guardians about on a day (docs/FEE_REMINDERS_ACCEPTANCE.md, F2 and F7).

Pure reading: nothing is sent or written here. The WhatsApp sending is messaging.services (shared with the absence digest).
"""
from main_app.models import Student

from .models import LedgerEntry
from .services import dues_for_students


def is_reminder_day(due_date, day, days_before, every_days, max_overdue):
    """True when `day` is a reminder day for an instalment due on `due_date` (F2)."""
    offset = (day - due_date).days
    if offset < 0:
        return days_before > 0 and -offset == days_before
    if offset == 0 or max_overdue <= 0:
        return False
    late = offset - 1  # day 1 overdue is the first reminder
    return late % every_days == 0 and late // every_days < max_overdue


def due_reminders(day, days_before, every_days, max_overdue):
    """{student: [InstalmentDue, ...]} for active students with an instalment that is still owed and has a reminder today."""
    student_ids = list(LedgerEntry.objects.filter(student__admin__is_active=True).values_list('student_id', flat=True).distinct())
    dues = dues_for_students(student_ids, day)
    students = Student.objects.select_related('admin').in_bulk([sid for sid, items in dues.items() if items])
    result = {}
    for sid, items in dues.items():
        due_today = [d for d in items if d.total_due > 0
                     and is_reminder_day(d.instalment.due_date, day, days_before, every_days, max_overdue)]
        if due_today:
            result[students[sid]] = due_today
    return result
