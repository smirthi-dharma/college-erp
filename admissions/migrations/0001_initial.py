import admissions.models
import django.db.models.deletion
import django.db.models.functions.text
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ('academics', '0002_enrolled_on_settable'),
        ('main_app', '0017_management_role'),
    ]

    operations = [
        migrations.CreateModel(
            name='AdmissionCycle',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text='For example, 2027–28 intake', max_length=40)),
                ('opens_on', models.DateField()),
                ('closes_on', models.DateField()),
                ('is_open', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='admission_cycles_created', to=settings.AUTH_USER_MODEL)),
                ('programme', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name='admission_cycles', to='academics.programme')),
            ],
            options={
                'ordering': ['-opens_on', 'programme__code', 'name'],
            },
        ),
        migrations.CreateModel(
            name='AdmissionApplication',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('first_name', models.CharField(max_length=150)),
                ('last_name', models.CharField(max_length=150)),
                ('email', models.EmailField(max_length=254)),
                ('phone', models.CharField(max_length=13)),
                ('date_of_birth', models.DateField()),
                ('gender', models.CharField(choices=[('M', 'Male'), ('F', 'Female')], max_length=1)),
                ('address', models.TextField()),
                ('previous_qualification', models.CharField(blank=True, default='', max_length=120)),
                ('previous_institution', models.CharField(blank=True, default='', max_length=150)),
                ('previous_result', models.CharField(blank=True, default='', help_text='Record the grade or scale used by the applicant.', max_length=50)),
                ('status', models.CharField(choices=[('submitted', 'Submitted'), ('under_review', 'Under review'),
                    ('offered', 'Offer made'), ('waitlisted', 'Waitlisted'), ('rejected', 'Not admitted'),
                    ('accepted', 'Offer accepted'), ('enrolled', 'Enrolled'), ('withdrawn', 'Withdrawn')],
                    db_index=True, default='submitted', max_length=16)),
                ('review_notes', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='admission_applications_created', to=settings.AUTH_USER_MODEL)),
                ('cycle', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name='applications', to='admissions.admissioncycle')),
                ('enrolled_student', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='admission_application', to='main_app.student')),
            ],
            options={
                'ordering': ['-created_at', '-pk'],
            },
        ),
        migrations.CreateModel(
            name='ApplicationDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('document_type', models.CharField(choices=[('identity', 'Identity proof'),
                    ('birth_certificate', 'Birth certificate'), ('school_marksheet', 'School marksheet'),
                    ('transfer_certificate', 'Transfer certificate'), ('community_certificate', 'Community certificate'),
                    ('other', 'Other document')], max_length=24)),
                ('file', models.FileField(upload_to=admissions.models.admission_document_path)),
                ('review_status', models.CharField(choices=[('pending', 'Pending review'), ('verified', 'Verified'),
                    ('rejected', 'Needs replacement')], default='pending', max_length=10)),
                ('review_note', models.CharField(blank=True, default='', max_length=300)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('application', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                    related_name='documents', to='admissions.admissionapplication')),
                ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='admission_documents_reviewed', to=settings.AUTH_USER_MODEL)),
                ('uploaded_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='admission_documents_uploaded', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['document_type', '-created_at', '-pk'],
            },
        ),
        migrations.AddConstraint(
            model_name='admissioncycle',
            constraint=models.UniqueConstraint(fields=('programme', 'name'), name='admission_cycle_programme_name_uniq'),
        ),
        migrations.AddConstraint(
            model_name='admissionapplication',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower('email'), 'cycle',
                name='admission_application_cycle_email_uniq'),
        ),
    ]
