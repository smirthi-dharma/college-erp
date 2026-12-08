from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('privacy_rights', '0002_datarightsexportlog'),
    ]

    operations = [
        migrations.AddField(
            model_name='datarightsrequest',
            name='correction_outcome',
            field=models.CharField(
                blank=True,
                choices=[
                    ('applied', 'Correction applied'),
                    ('already_correct', 'Existing record is correct'),
                    ('not_applied', 'Correction not applied'),
                ],
                default='',
                max_length=20,
            ),
        ),
    ]
