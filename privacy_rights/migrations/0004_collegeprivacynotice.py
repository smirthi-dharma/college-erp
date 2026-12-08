from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('privacy_rights', '0003_datarightsrequest_correction_outcome'),
    ]

    operations = [
        migrations.CreateModel(
            name='CollegePrivacyNotice',
            fields=[
                ('id', models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ('contact_name', models.CharField(blank=True, default='', max_length=120)),
                ('contact_email', models.EmailField(blank=True, default='', max_length=254)),
                ('contact_phone', models.CharField(blank=True, default='', max_length=40)),
                ('notice_text', models.TextField(blank=True, default='', max_length=10000)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'college privacy notice',
                'verbose_name_plural': 'college privacy notice',
            },
        ),
    ]
