from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('privacy_rights', '0004_collegeprivacynotice'),
    ]

    operations = [
        migrations.AddField(
            model_name='datarightsrequest',
            name='erasure_review_completed',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='datarightsrequest',
            name='erasure_review_notes',
            field=models.TextField(blank=True, default=''),
        ),
    ]
