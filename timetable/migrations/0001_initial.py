import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F
from django.db.models.functions.text import Lower


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ('academics', '0002_enrolled_on_settable'),
    ]

    operations = [
        migrations.CreateModel(
            name='Classroom',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80)),
                ('kind', models.CharField(choices=[('room', 'Classroom'), ('lab', 'Laboratory'), ('lecture_hall', 'Lecture hall')], default='room', max_length=12)),
                ('capacity', models.PositiveIntegerField(blank=True, null=True)),
            ],
            options={'ordering': ['name']},
        ),
        migrations.CreateModel(
            name='TimetableSlot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('weekday', models.PositiveSmallIntegerField(choices=[(0, 'Monday'), (1, 'Tuesday'), (2, 'Wednesday'), (3, 'Thursday'), (4, 'Friday'), (5, 'Saturday')])),
                ('period', models.PositiveSmallIntegerField(choices=[(1, 'Period 1'), (2, 'Period 2'), (3, 'Period 3'), (4, 'Period 4'), (5, 'Period 5'), (6, 'Period 6'), (7, 'Period 7'), (8, 'Period 8')])),
                ('start_time', models.TimeField()),
                ('end_time', models.TimeField()),
                ('offering', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='timetable_slots', to='academics.subjectoffering')),
                ('room', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='timetable_slots', to='timetable.classroom')),
            ],
            options={'ordering': ['weekday', 'start_time', 'offering__section__batch__programme__code']},
        ),
        migrations.AddConstraint(
            model_name='classroom',
            constraint=models.UniqueConstraint(Lower('name'), name='uniq_classroom_name_ci'),
        ),
        migrations.AddConstraint(
            model_name='timetableslot',
            constraint=models.UniqueConstraint(fields=('offering', 'weekday', 'period'), name='uniq_offering_weekday_period'),
        ),
        migrations.AddConstraint(
            model_name='timetableslot',
            constraint=models.CheckConstraint(condition=models.Q(('start_time__lt', F('end_time'))), name='timetable_slot_positive_duration'),
        ),
    ]
