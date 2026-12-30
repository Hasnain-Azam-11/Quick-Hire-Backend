from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0001_initial'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='payout',
            constraint=models.UniqueConstraint(
                condition=models.Q(('payout_type', 'monthly_salary')),
                fields=('worker', 'period_month'),
                name='unique_monthly_salary_per_worker_and_month',
            ),
        ),
    ]
