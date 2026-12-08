

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('fees', '0003_online_payments'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='instalment',
            name='charges_fine',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='instalment',
            name='is_opening',
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name='OpeningImport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('file_name', models.CharField(max_length=255)),
                ('file_sha256', models.CharField(max_length=64)),
                ('due_date', models.DateField()),
                ('charges_fine', models.BooleanField(default=False)),
                ('rows', models.PositiveIntegerField(default=0)),
                ('total', models.PositiveBigIntegerField(default=0)),
                ('status', models.CharField(choices=[('applied', 'Applied'), ('rolled_back', 'Rolled back')], default='applied', max_length=12)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('rolled_back_at', models.DateTimeField(blank=True, null=True)),
                ('imported_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('rolled_back_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddField(
            model_name='ledgerentry',
            name='opening_import',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='entries', to='fees.openingimport'),
        ),
    ]
