import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main_app', '0017_management_role'),
    ]

    operations = [
        migrations.CreateModel(
            name='DataRightsRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('request_type', models.CharField(choices=[('access', 'Access my information'), ('correction', 'Correct or update my information'), ('erasure', 'Request erasure'), ('grievance', 'Raise a privacy grievance')], max_length=12)),
                ('intake_channel', models.CharField(choices=[('student_portal', 'Student portal'), ('email', 'Email'), ('phone', 'Phone'), ('in_person', 'In person'), ('admin_entered', 'Entered by college admin')], default='admin_entered', max_length=20)),
                ('identity_status', models.CharField(choices=[('pending', 'Pending'), ('verified', 'Verified'), ('insufficient', 'More information required')], default='pending', max_length=12)),
                ('status', models.CharField(choices=[('received', 'Received'), ('identity_check', 'Checking identity'), ('in_review', 'In review'), ('awaiting_info', 'Waiting for information'), ('fulfilled', 'Completed'), ('declined', 'Declined')], db_index=True, default='received', max_length=20)),
                ('request_details', models.TextField(blank=True, default='')),
                ('response_summary', models.TextField(blank=True, default='')),
                ('internal_notes', models.TextField(blank=True, default='')),
                ('submitted_at', models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='data_rights_requests_created', to=settings.AUTH_USER_MODEL)),
                ('guardian', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='data_rights_requests', to='main_app.guardian')),
                ('student', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='data_rights_requests', to='main_app.student')),
            ],
            options={'ordering': ['-submitted_at', '-pk']},
        ),
    ]
