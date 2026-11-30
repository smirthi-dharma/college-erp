

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main_app', '0017_management_role'),
    ]

    operations = [
        migrations.AlterField(
            model_name='customuser',
            name='user_type',
            field=models.CharField(choices=[('1', 'College admin'), ('2', 'Staff'), ('3', 'Student'), ('4', 'Head of department'), ('5', 'Management / Principal'), ('6', 'Accounts')], default='3', max_length=1),
        ),
    ]
