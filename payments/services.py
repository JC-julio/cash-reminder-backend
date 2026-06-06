from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .models import CardSettings, Installment, Payment


def add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def month_key(value: date) -> str:
    return value.strftime("%Y-%m")


def money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


def date_with_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def first_card_due_date(purchase_date: date, closing_day: int, due_day: int) -> date:
    closing_date = date_with_day(purchase_date.year, purchase_date.month, closing_day)
    if purchase_date > closing_date:
        closing_date = add_months(closing_date, 1)

    due_date = date_with_day(closing_date.year, closing_date.month, due_day)
    if due_date <= closing_date:
        due_date = date_with_day(*_next_month(closing_date), due_day)
    return due_date


def _next_month(value: date) -> tuple[int, int]:
    next_month = add_months(date(value.year, value.month, 1), 1)
    return next_month.year, next_month.month


def rebuild_installments(payment: Payment, card_settings: CardSettings | None = None) -> None:
    payment.installments.all().delete()
    amounts = payment.installment_amounts()
    if payment.payment_type == Payment.PaymentType.CASH:
        first_due_date = payment.purchase_date
    else:
        settings = card_settings or CardSettings.load()
        first_due_date = first_card_due_date(
            payment.purchase_date,
            settings.closing_day,
            settings.due_day,
        )

    Installment.objects.bulk_create(
        [
            Installment(
                payment=payment,
                number=index + 1,
                amount=amount,
                due_date=add_months(first_due_date, index),
                paid_at=payment.purchase_date if payment.payment_type == Payment.PaymentType.CASH else None,
            )
            for index, amount in enumerate(amounts)
        ]
    )


def installment_status(installment: Installment, today: date | None = None) -> str:
    current_date = today or date.today()
    if installment.paid_at:
        return "paid"
    if installment.due_date < current_date:
        return "overdue"
    if installment.due_date == current_date:
        return "due_today"
    return "pending"


def payment_timeline_entries(payment: Payment) -> list[dict]:
    entries = []

    for installment in payment.installments.all():
        entries.append(
            {
                "id": installment.id,
                "payment_id": payment.id,
                "description": payment.description,
                "category": payment.category.name if payment.category else "",
                "category_color": payment.category.color if payment.category else "",
                "purchase_date": payment.purchase_date.isoformat(),
                "payment_type": payment.payment_type,
                "installment_number": installment.number,
                "installments_count": payment.installments_count,
                "amount": money(installment.amount),
                "month": month_key(installment.due_date),
                "due_date": installment.due_date.isoformat(),
                "paid_at": installment.paid_at.isoformat() if installment.paid_at else None,
                "status": installment_status(installment),
            }
        )

    return entries


def build_monthly_summary(payments) -> list[dict]:
    payments = list(payments)
    today = date.today()

    if not payments:
        return [
            {
                "month": month_key(today),
                "cash_total": "0.00",
                "invoice_total": "0.00",
                "total": "0.00",
                "remaining_invoice_after_month": "0.00",
                "paid_total": "0.00",
                "open_total": "0.00",
                "overdue_total": "0.00",
                "entries": [],
            }
        ]

    entries_by_month = defaultdict(list)
    for payment in payments:
        for entry in payment_timeline_entries(payment):
            entries_by_month[entry["month"]].append(entry)

    all_entries = [entry for entries in entries_by_month.values() for entry in entries]
    if not all_entries:
        return []

    first_due_date = min(date.fromisoformat(entry["due_date"]) for entry in all_entries)
    last_due_date = max(date.fromisoformat(entry["due_date"]) for entry in all_entries)
    months = []
    cursor = date(first_due_date.year, first_due_date.month, 1)
    end = date(last_due_date.year, last_due_date.month, 1)

    while cursor <= end:
        current_month = month_key(cursor)
        entries = sorted(entries_by_month[current_month], key=lambda item: (item["due_date"], item["description"]))
        cash_total = sum(
            (
                Decimal(entry["amount"])
                for entry in entries
                if entry["payment_type"] == Payment.PaymentType.CASH
            ),
            start=Decimal("0.00"),
        )
        invoice_total = sum(
            (
                Decimal(entry["amount"])
                for entry in entries
                if entry["payment_type"] == Payment.PaymentType.CARD
            ),
            start=Decimal("0.00"),
        )
        remaining_invoice = sum(
            (
                Decimal(entry["amount"])
                for future_month, future_entries in entries_by_month.items()
                if future_month > current_month
                for entry in future_entries
                if entry["payment_type"] == Payment.PaymentType.CARD
                and entry["status"] != "paid"
            ),
            start=Decimal("0.00"),
        )
        paid_total = sum(
            (Decimal(entry["amount"]) for entry in entries if entry["status"] == "paid"),
            start=Decimal("0.00"),
        )
        open_total = sum(
            (Decimal(entry["amount"]) for entry in entries if entry["status"] != "paid"),
            start=Decimal("0.00"),
        )
        overdue_total = sum(
            (Decimal(entry["amount"]) for entry in entries if entry["status"] == "overdue"),
            start=Decimal("0.00"),
        )

        months.append(
            {
                "month": current_month,
                "cash_total": money(cash_total),
                "invoice_total": money(invoice_total),
                "total": money(cash_total + invoice_total),
                "remaining_invoice_after_month": money(remaining_invoice),
                "paid_total": money(paid_total),
                "open_total": money(open_total),
                "overdue_total": money(overdue_total),
                "entries": entries,
            }
        )
        cursor = add_months(cursor, 1)

    return months
