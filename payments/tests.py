import json
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .models import CardSettings, Category, Installment, Payment
from .services import first_card_due_date


class PaymentsApiTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Assinaturas", color="#2563eb")
        CardSettings.objects.update_or_create(
            pk=1,
            defaults={"closing_day": 5, "due_day": 15},
        )

    def post_json(self, path, payload):
        return self.client.post(
            path,
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_dashboard_is_available_without_authentication(self):
        response = self.client.get("/api/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["payments"], [])
        self.assertEqual(response.json()["categories"][0]["name"], "Assinaturas")
        self.assertEqual(response.json()["card_settings"]["closing_day"], 5)

    def test_purchase_on_closing_day_enters_current_invoice(self):
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Bicicleta",
                "category_id": self.category.id,
                "amount": "300.00",
                "purchase_date": "2026-06-05",
                "installments_count": 3,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            [entry["due_date"] for entry in response.json()["installment_preview"]],
            ["2026-06-15", "2026-07-15", "2026-08-15"],
        )
        self.assertEqual(
            [entry["amount"] for entry in response.json()["installment_preview"]],
            ["100.00", "100.00", "100.00"],
        )

    def test_purchase_after_closing_day_enters_next_invoice(self):
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Notebook",
                "amount": "100.00",
                "purchase_date": "2026-06-06",
                "installments_count": 2,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["first_due_date"], "2026-07-15")

    def test_one_installment_on_card_can_be_paid_next_month(self):
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Compra em 1x",
                "amount": "150.00",
                "purchase_date": "2026-06-06",
                "installments_count": 1,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["first_due_date"], "2026-07-15")
        self.assertEqual(len(response.json()["installment_preview"]), 1)
        self.assertEqual(response.json()["installment_preview"][0]["amount"], "150.00")

    def test_one_installment_uses_card_due_date(self):
        response = self.post_json(
            "/api/payments/",
            {
                "description": "ChatGPT",
                "category_id": self.category.id,
                "amount": "100.00",
                "purchase_date": "2026-06-05",
                "installments_count": 1,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["installment_preview"][0]["due_date"], "2026-06-15")

        month = self.client.get("/api/monthly-summary/").json()[0]
        self.assertEqual(month["invoice_total"], "100.00")
        self.assertEqual(month["open_total"], "100.00")

    def test_cash_payment_today_is_created_as_paid(self):
        today = timezone.localdate()
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Mercado",
                "amount": "80.00",
                "purchase_date": today.isoformat(),
                "payment_type": "cash",
                "installments_count": 12,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["installments_count"], 1)
        self.assertEqual(response.json()["installment_preview"][0]["due_date"], today.isoformat())
        self.assertEqual(response.json()["installment_preview"][0]["status"], "paid")

    def test_cash_payment_in_the_past_is_accepted(self):
        payment_date = timezone.localdate() - timedelta(days=10)
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Padaria",
                "amount": "25.00",
                "purchase_date": payment_date.isoformat(),
                "payment_type": "cash",
                "installments_count": 1,
            },
        )

        self.assertEqual(response.status_code, 201)
        month = self.client.get("/api/monthly-summary/").json()[0]
        self.assertEqual(month["cash_total"], "25.00")
        self.assertEqual(month["paid_total"], "25.00")
        self.assertEqual(month["invoice_total"], "0.00")

    def test_cash_payment_in_the_future_is_rejected(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Pagamento futuro",
                "amount": "50.00",
                "purchase_date": tomorrow.isoformat(),
                "payment_type": "cash",
                "installments_count": 1,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("purchase_date", response.json())

    def test_cash_payment_can_be_edited(self):
        today = timezone.localdate()
        created = self.post_json(
            "/api/payments/",
            {
                "description": "Mercado",
                "amount": "80.00",
                "purchase_date": today.isoformat(),
                "payment_type": "cash",
                "installments_count": 1,
            },
        )

        response = self.client.patch(
            f"/api/payments/{created.json()['id']}/",
            data=json.dumps(
                {
                    "description": "Mercado do mês",
                    "amount": "95.50",
                    "purchase_date": (today - timedelta(days=1)).isoformat(),
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["description"], "Mercado do mês")
        self.assertEqual(response.json()["amount"], "95.50")
        self.assertEqual(response.json()["installment_preview"][0]["status"], "paid")
        self.assertEqual(
            response.json()["installment_preview"][0]["due_date"],
            (today - timedelta(days=1)).isoformat(),
        )

    def test_unpaid_card_payment_can_be_edited(self):
        created = self.post_json(
            "/api/payments/",
            {
                "description": "Bicicleta",
                "amount": "300.00",
                "purchase_date": "2026-06-05",
                "payment_type": "card",
                "installments_count": 3,
            },
        )

        response = self.client.patch(
            f"/api/payments/{created.json()['id']}/",
            data=json.dumps({"amount": "400.00", "installments_count": 4}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["amount"], "400.00")
        self.assertEqual(len(response.json()["installment_preview"]), 4)
        self.assertEqual(response.json()["installment_preview"][0]["amount"], "100.00")

    def test_installment_can_be_marked_as_paid(self):
        payment = Payment.objects.create(
            description="Mercado",
            amount="250.00",
            purchase_date="2026-06-05",
            installments_count=1,
        )
        installment = Installment.objects.create(
            payment=payment,
            number=1,
            amount="250.00",
            due_date="2026-06-15",
        )

        response = self.client.patch(
            f"/api/installments/{installment.id}/",
            data=json.dumps({"paid": True}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "paid")
        installment.refresh_from_db()
        self.assertIsNotNone(installment.paid_at)

    def test_deleting_payment_also_deletes_its_installments(self):
        created = self.post_json(
            "/api/payments/",
            {
                "description": "Bicicleta",
                "amount": "300.00",
                "purchase_date": "2026-06-05",
                "installments_count": 3,
            },
        )

        payment_id = created.json()["id"]
        self.assertEqual(Installment.objects.filter(payment_id=payment_id).count(), 3)

        response = self.client.delete(f"/api/payments/{payment_id}/")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Payment.objects.filter(id=payment_id).exists())
        self.assertFalse(Installment.objects.filter(payment_id=payment_id).exists())

    def test_category_crud_and_protected_deletion(self):
        created = self.post_json(
            "/api/categories/",
            {"name": "Transporte", "color": "#dc2626"},
        )
        self.assertEqual(created.status_code, 201)

        Payment.objects.create(
            description="Ônibus",
            category_id=created.json()["id"],
            amount="20.00",
            purchase_date="2026-06-05",
            installments_count=1,
        )
        deleted = self.client.delete(f"/api/categories/{created.json()['id']}/")
        self.assertEqual(deleted.status_code, 400)

    def test_unused_category_can_be_deleted(self):
        category = Category.objects.create(name="Lazer", color="#9333ea")

        response = self.client.delete(f"/api/categories/{category.id}/")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Category.objects.filter(id=category.id).exists())

    def test_card_settings_are_updated(self):
        response = self.client.patch(
            "/api/card-settings/",
            data=json.dumps({"closing_day": 10, "due_day": 20}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["closing_day"], 10)
        self.assertEqual(response.json()["due_day"], 20)

    def test_due_date_handles_due_day_before_closing_day(self):
        calculated = first_card_due_date(
            purchase_date=Payment._meta.get_field("purchase_date").to_python("2026-06-20"),
            closing_day=25,
            due_day=5,
        )

        self.assertEqual(calculated.isoformat(), "2026-07-05")

    def test_rejects_more_than_fifteen_installments(self):
        response = self.post_json(
            "/api/payments/",
            {
                "description": "Compra",
                "amount": "100.00",
                "purchase_date": "2026-06-05",
                "installments_count": 16,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("installments_count", response.json())

    def test_cors_preflight_is_accepted(self):
        response = self.client.options(
            "/api/dashboard/",
            headers={"origin": "http://localhost:5173"},
        )

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://localhost:5173")
