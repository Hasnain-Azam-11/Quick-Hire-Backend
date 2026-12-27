from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('Client', '0002_normalize_phone_numbers'),
    ]

    operations = [
        migrations.AlterField(
            model_name='clientprofile',
            name='phone_number',
            field=models.CharField(blank=True, max_length=15, null=True, unique=True),
        ),
    ]
