

import datetime
import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main_app', '0018_accounts_role'),
        ('messaging', '0002_digestmessage_last_resent_at_and_more'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='digestrun',
            options={'ordering': ['-date', 'kind', 'mode']},
        ),
        migrations.RemoveConstraint(
            model_name='digestmessage',
            name='uniq_message_per_guardian_day_mode',
        ),
        migrations.RemoveConstraint(
            model_name='digestrun',
            name='uniq_digest_run_per_day_and_mode',
        ),
        migrations.AddField(
            model_name='digestmessage',
            name='kind',
            field=models.CharField(choices=[('absence', 'Absence digest'), ('fee_reminder', 'Fee reminder')], default='absence', max_length=12),
        ),
        migrations.AddField(
            model_name='digestrun',
            name='kind',
            field=models.CharField(choices=[('absence', 'Absence digest'), ('fee_reminder', 'Fee reminder')], default='absence', max_length=12),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_days_before',
            field=models.PositiveSmallIntegerField(default=3, help_text='0 = no reminder before the due date.', validators=[django.core.validators.MaxValueValidator(30)], verbose_name='Days before the due date'),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_dry_run',
            field=models.BooleanField(default=True, verbose_name='Fee reminders in dry run (send nothing)'),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_enabled',
            field=models.BooleanField(default=False, verbose_name='Fee reminders on'),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_every_days',
            field=models.PositiveSmallIntegerField(default=7, help_text='Starting the day after the due date.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(30)], verbose_name='Overdue: remind every N days'),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_max_overdue',
            field=models.PositiveSmallIntegerField(default=4, validators=[django.core.validators.MaxValueValidator(10)], verbose_name='Overdue: at most this many reminders'),
        ),
        migrations.AddField(
            model_name='digestsettings',
            name='fee_send_time',
            field=models.TimeField(default=datetime.time(10, 0), help_text='India time (IST).', verbose_name='Fee reminder time'),
        ),
        migrations.AddConstraint(
            model_name='digestmessage',
            constraint=models.UniqueConstraint(fields=('kind', 'guardian', 'digest_date', 'mode'), name='uniq_message_per_kind_guardian_day_mode'),
        ),
        migrations.AddConstraint(
            model_name='digestrun',
            constraint=models.UniqueConstraint(fields=('kind', 'date', 'mode'), name='uniq_digest_run_per_kind_day_mode'),
        ),
    ]
