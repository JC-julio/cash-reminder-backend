from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def add_months(value, months):
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def date_with_day(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))


def first_due_date(purchase_date, closing_day=5, due_day=15):
    closing_date = date_with_day(purchase_date.year, purchase_date.month, closing_day)
    if purchase_date > closing_date:
        closing_date = add_months(closing_date, 1)

    due_date = date_with_day(closing_date.year, closing_date.month, due_day)
    if due_date <= closing_date:
        next_month = add_months(date(closing_date.year, closing_date.month, 1), 1)
        due_date = date_with_day(next_month.year, next_month.month, due_day)
    return due_date


def migrate_existing_data(apps, schema_editor):
    Category = apps.get_model("payments", "Category")
    CardSettings = apps.get_model("payments", "CardSettings")
    Installment = apps.get_model("payments", "Installment")
    Payment = apps.get_model("payments", "Payment")

    CardSettings.objects.get_or_create(pk=1, defaults={"closing_day": 5, "due_day": 15})

    for payment in Payment.objects.all():
        category_name = payment.legacy_category.strip()
        if category_name:
            category, _ = Category.objects.get_or_create(name=category_name)
            payment.category = category

        amounts_count = payment.installments_count if payment.payment_type == "installment" else 1
        total_cents = int((payment.amount * 100).to_integral_value(rounding=ROUND_HALF_UP))
        base_cents, extra_cents = divmod(total_cents, amounts_count)
        first_payment_due = (
            first_due_date(payment.purchase_date)
            if payment.payment_type == "installment"
            else payment.purchase_date
        )
        if payment.payment_type == "cash":
            payment.due_date = payment.purchase_date
        payment.save(update_fields=["category", "due_date"])

        Installment.objects.bulk_create(
            [
                Installment(
                    payment=payment,
                    number=index + 1,
                    amount=(Decimal(base_cents + (1 if index < extra_cents else 0)) / Decimal("100")),
                    due_date=add_months(first_payment_due, index),
                )
                for index in range(amounts_count)
            ]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(
            model_name="payment",
            old_name="category",
            new_name="legacy_category",
        ),
        migrations.CreateModel(
            name="CardSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "closing_day",
                    models.PositiveSmallIntegerField(
                        default=5,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(31),
                        ],
                        verbose_name="dia de fechamento",
                    ),
                ),
                (
                    "due_day",
                    models.PositiveSmallIntegerField(
                        default=15,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(31),
                        ],
                        verbose_name="dia de vencimento",
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="atualizada em")),
            ],
            options={
                "verbose_name": "configuração do cartão",
                "verbose_name_plural": "configurações do cartão",
            },
        ),
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True, verbose_name="nome")),
                ("color", models.CharField(default="#047857", max_length=7, verbose_name="cor")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="criada em")),
            ],
            options={
                "verbose_name": "categoria",
                "verbose_name_plural": "categorias",
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="payment",
            name="due_date",
            field=models.DateField(blank=True, null=True, verbose_name="vencimento à vista"),
        ),
        migrations.AddField(
            model_name="payment",
            name="category",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="payments",
                to="payments.category",
                verbose_name="categoria",
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="purchase_date",
            field=models.DateField(verbose_name="data da compra"),
        ),
        migrations.CreateModel(
            name="Installment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.PositiveSmallIntegerField(verbose_name="número")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="valor")),
                ("due_date", models.DateField(verbose_name="vencimento")),
                ("paid_at", models.DateField(blank=True, null=True, verbose_name="paga em")),
                (
                    "payment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="installments",
                        to="payments.payment",
                        verbose_name="pagamento",
                    ),
                ),
            ],
            options={
                "verbose_name": "parcela",
                "verbose_name_plural": "parcelas",
                "ordering": ["due_date", "number"],
            },
        ),
        migrations.AddConstraint(
            model_name="installment",
            constraint=models.UniqueConstraint(
                fields=("payment", "number"),
                name="unique_payment_installment_number",
            ),
        ),
        migrations.RunPython(migrate_existing_data, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="payment",
            name="legacy_category",
        ),
    ]
