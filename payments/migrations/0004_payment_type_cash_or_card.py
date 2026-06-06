from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0003_all_payments_use_card_due_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="payment_type",
            field=models.CharField(
                choices=[("cash", "À vista"), ("card", "Cartão")],
                default="card",
                max_length=10,
                verbose_name="forma de pagamento",
            ),
        ),
    ]
