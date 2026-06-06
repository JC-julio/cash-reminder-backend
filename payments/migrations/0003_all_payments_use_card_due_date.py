from calendar import monthrange
from datetime import date

from django.db import migrations


def add_months(value, months):
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def date_with_day(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))


def first_card_due_date(purchase_date, closing_day, due_day):
    closing_date = date_with_day(purchase_date.year, purchase_date.month, closing_day)
    if purchase_date > closing_date:
        closing_date = add_months(closing_date, 1)

    due_date = date_with_day(closing_date.year, closing_date.month, due_day)
    if due_date <= closing_date:
        next_month = add_months(date(closing_date.year, closing_date.month, 1), 1)
        due_date = date_with_day(next_month.year, next_month.month, due_day)
    return due_date


def normalize_payments(apps, schema_editor):
    CardSettings = apps.get_model("payments", "CardSettings")
    Payment = apps.get_model("payments", "Payment")

    settings, _ = CardSettings.objects.get_or_create(
        pk=1,
        defaults={"closing_day": 5, "due_day": 15},
    )

    for payment in Payment.objects.prefetch_related("installments"):
        if payment.payment_type == "cash":
            payment.installments_count = 1
            payment.save(update_fields=["installments_count"])

        first_due = first_card_due_date(
            payment.purchase_date,
            settings.closing_day,
            settings.due_day,
        )
        for installment in payment.installments.all():
            installment.due_date = add_months(first_due, installment.number - 1)
            installment.save(update_fields=["due_date"])


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0002_categories_card_settings_and_installments"),
    ]

    operations = [
        migrations.RunPython(normalize_payments, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="payment",
            name="due_date",
        ),
        migrations.RemoveField(
            model_name="payment",
            name="payment_type",
        ),
    ]
