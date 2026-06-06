from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Payment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("description", models.CharField(max_length=160, verbose_name="descrição")),
                ("category", models.CharField(blank=True, max_length=80, verbose_name="categoria")),
                (
                    "amount",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=10,
                        validators=[MinValueValidator(Decimal("0.01"))],
                        verbose_name="valor total",
                    ),
                ),
                ("purchase_date", models.DateField(verbose_name="data do pagamento")),
                (
                    "payment_type",
                    models.CharField(
                        choices=[("cash", "À vista"), ("installment", "Parcelado")],
                        default="cash",
                        max_length=20,
                        verbose_name="forma de pagamento",
                    ),
                ),
                ("installments_count", models.PositiveSmallIntegerField(default=1, verbose_name="parcelas")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="criado em")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="atualizado em")),
            ],
            options={
                "ordering": ["-purchase_date", "-created_at"],
            },
        ),
    ]
