from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from academics.models import SubjectOffering


class Classroom(models.Model):
    ROOM, LAB, LECTURE_HALL = 'room', 'lab', 'lecture_hall'
    KIND = [(ROOM, 'Classroom'), (LAB, 'Laboratory'), (LECTURE_HALL, 'Lecture hall')]

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=12, choices=KIND, default=ROOM)
    capacity = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(Lower('name'), name='uniq_classroom_name_ci')]

    def __str__(self):
        return self.name

    def clean(self):
        self.name = (self.name or '').strip()
        super().clean()


class TimetableSlot(models.Model):
    WEEKDAYS = [(0, 'Monday'), (1, 'Tuesday'), (2, 'Wednesday'), (3, 'Thursday'), (4, 'Friday'), (5, 'Saturday')]
    PERIODS = [(n, f'Period {n}') for n in range(1, 9)]

    offering = models.ForeignKey(SubjectOffering, on_delete=models.PROTECT, related_name='timetable_slots')
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    period = models.PositiveSmallIntegerField(choices=PERIODS)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.ForeignKey(Classroom, null=True, blank=True, on_delete=models.PROTECT, related_name='timetable_slots')

    class Meta:
        ordering = ['weekday', 'start_time', 'offering__section__batch__programme__code']
        constraints = [
            models.UniqueConstraint(fields=['offering', 'weekday', 'period'], name='uniq_offering_weekday_period'),
            models.CheckConstraint(condition=Q(start_time__lt=F('end_time')), name='timetable_slot_positive_duration'),
        ]

    def __str__(self):
        return f'{self.offering} · {self.get_weekday_display()} · P{self.period}'

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': 'End time must be after the start time.'})
        if not (self.offering_id and self.weekday is not None and self.period and self.start_time and self.end_time):
            return

        duplicate = TimetableSlot.objects.filter(offering_id=self.offering_id, weekday=self.weekday, period=self.period)
        if self.pk:
            duplicate = duplicate.exclude(pk=self.pk)
        if duplicate.exists():
            raise ValidationError({'period': 'This offering already has a timetable entry for that day and period.'})

        slots = TimetableSlot.objects.filter(
            weekday=self.weekday,
            offering__term_id=self.offering.term_id,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        ).select_related('offering__subject', 'offering__section', 'offering__faculty__admin', 'room')
        if self.pk:
            slots = slots.exclude(pk=self.pk)

        for existing in slots:
            conflicts = []
            if existing.offering.section_id == self.offering.section_id:
                conflicts.append('section')
            if existing.offering.faculty_id == self.offering.faculty_id:
                conflicts.append('faculty member')
            if self.room_id and existing.room_id == self.room_id:
                conflicts.append(f'room {self.room.name}')
            if conflicts:
                detail = ', '.join(conflicts)
                raise ValidationError(
                    f'{detail.capitalize()} is already scheduled for {existing.offering.subject.code} '
                    f'({existing.start_time:%H:%M}–{existing.end_time:%H:%M}) at an overlapping time.'
                )
