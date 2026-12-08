import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('privacy_rights', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='DataRightsExportLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('exported_by_id', models.BigIntegerField(blank=True, null=True)),
                ('exported_by_email', models.EmailField(blank=True, default='', max_length=254)),
                ('exported_by_role', models.CharField(blank=True, default='', max_length=1)),
                ('student_id', models.PositiveBigIntegerField(db_index=True)),
                ('content_digest', models.CharField(max_length=64)),
                ('scope_version', models.CharField(default='student-v1', max_length=32)),
                ('generated_at', models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='export_logs', to='privacy_rights.datarightsrequest')),
            ],
            options={'ordering': ['-generated_at', '-pk']},
        ),
    ]
