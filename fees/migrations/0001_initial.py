

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('academics', '0002_enrolled_on_settable'),
        ('main_app', '0018_accounts_role'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='FeeHead',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=60, unique=True)),
                ('order', models.PositiveSmallIntegerField(default=10)),
                ('optional', models.BooleanField(default=False, help_text='Charged only to students it is assigned to (for example bus).')),
            ],
            options={
                'ordering': ['order', 'name'],
            },
        ),
        migrations.CreateModel(
            name='FeeSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('receipt_prefix', models.CharField(default='RCPT', max_length=20)),
                ('college_address', models.TextField(blank=True, default='')),
            ],
        ),
        migrations.CreateModel(
            name='ReceiptCounter',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('financial_year', models.CharField(max_length=7, unique=True)),
                ('last', models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name='FeeStructure',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('fine_kind', models.CharField(choices=[('none', 'No late fine'), ('flat', 'A flat amount once the due date has passed'), ('per_day', 'An amount per day after the due date')], default='none', max_length=10)),
                ('fine_amount', models.PositiveBigIntegerField(default=0)),
                ('fine_cap', models.PositiveBigIntegerField(default=0)),
                ('batch', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='fee_structure', to='academics.batch')),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.CreateModel(
            name='Instalment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.PositiveSmallIntegerField()),
                ('name', models.CharField(max_length=60)),
                ('due_date', models.DateField()),
                ('structure', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='instalments', to='fees.feestructure')),
            ],
            options={
                'ordering': ['due_date', 'number'],
            },
        ),
        migrations.CreateModel(
            name='Concession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('percent', 'Percent off'), ('amount', 'Fixed amount off (per instalment)')], max_length=10)),
                ('percent', models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ('amount', models.PositiveBigIntegerField(blank=True, null=True)),
                ('reason', models.CharField(choices=[('merit', 'Merit'), ('sibling', 'Sibling'), ('staff_ward', 'Staff ward'), ('government', 'Government scholarship'), ('management', 'Management quota'), ('other', 'Other')], max_length=20)),
                ('note', models.CharField(blank=True, default='', max_length=300)),
                ('status', models.CharField(choices=[('requested', 'Waiting for approval'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='requested', max_length=10)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('requested_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='concessions', to='main_app.student')),
                ('head', models.ForeignKey(blank=True, help_text='Empty: every head.', null=True, on_delete=django.db.models.deletion.PROTECT, to='fees.feehead')),
                ('instalment', models.ForeignKey(blank=True, help_text='Empty: every instalment.', null=True, on_delete=django.db.models.deletion.PROTECT, to='fees.instalment')),
            ],
            options={
                'ordering': ['-created_at', '-pk'],
            },
        ),
        migrations.CreateModel(
            name='InstalmentAmount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.PositiveBigIntegerField()),
                ('head', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='fees.feehead')),
                ('instalment', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='amounts', to='fees.instalment')),
            ],
            options={
                'ordering': ['head__order', 'head__name'],
            },
        ),
        migrations.CreateModel(
            name='OptionalHead',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('head', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='fees.feehead')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='optional_heads', to='main_app.student')),
            ],
        ),
        migrations.CreateModel(
            name='Receipt',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('financial_year', models.CharField(max_length=7)),
                ('number', models.PositiveIntegerField()),
                ('prefix', models.CharField(max_length=20)),
                ('mode', models.CharField(choices=[('cash', 'Cash'), ('cheque', 'Cheque'), ('dd', 'Demand draft'), ('bank', 'Bank transfer / NEFT'), ('upi', "UPI to the college's own QR")], max_length=10)),
                ('reference', models.CharField(blank=True, default='', max_length=100)),
                ('amount', models.PositiveBigIntegerField()),
                ('paid_on', models.DateField()),
                ('status', models.CharField(choices=[('cleared', 'Received'), ('pending', 'Pending clearance'), ('bounced', 'Bounced'), ('cancelled', 'Cancelled')], max_length=10)),
                ('status_note', models.CharField(blank=True, default='', max_length=300)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('received_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='receipts', to='main_app.student')),
            ],
            options={
                'ordering': ['-financial_year', '-number'],
            },
        ),
        migrations.CreateModel(
            name='LedgerEntry',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('charge', 'Charge'), ('concession', 'Concession'), ('fine', 'Late fine'), ('payment', 'Payment'), ('waiver', 'Fine waived')], max_length=12)),
                ('amount', models.BigIntegerField()),
                ('on_date', models.DateField(default=django.utils.timezone.localdate)),
                ('note', models.CharField(blank=True, default='', max_length=300)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('concession', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='entries', to='fees.concession')),
                ('created_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('head', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='fees.feehead')),
                ('instalment', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ledger', to='fees.instalment')),
                ('reverses', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reversed_by', to='fees.ledgerentry')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ledger', to='main_app.student')),
                ('receipt', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='entries', to='fees.receipt')),
            ],
            options={
                'ordering': ['created_at', 'pk'],
            },
        ),
        migrations.AddConstraint(
            model_name='instalment',
            constraint=models.UniqueConstraint(fields=('structure', 'number'), name='uniq_instalment_number'),
        ),
        migrations.AddConstraint(
            model_name='instalmentamount',
            constraint=models.UniqueConstraint(fields=('instalment', 'head'), name='uniq_instalment_head'),
        ),
        migrations.AddConstraint(
            model_name='optionalhead',
            constraint=models.UniqueConstraint(fields=('student', 'head'), name='uniq_optional_head'),
        ),
        migrations.AddConstraint(
            model_name='receipt',
            constraint=models.UniqueConstraint(fields=('financial_year', 'number'), name='uniq_receipt_number'),
        ),
        migrations.AddIndex(
            model_name='ledgerentry',
            index=models.Index(fields=['student', 'instalment'], name='fees_ledger_student_232ada_idx'),
        ),
    ]
