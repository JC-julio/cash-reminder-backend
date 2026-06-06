from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Category(models.Model):
    name = models.CharField("nome", max_length=80, unique=True)
    color = models.CharField("cor", max_length=7, default="#047857")
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "categoria"
        verbose_name_plural = "categorias"

    def __str__(self) -> str:
        return self.name


class CardSettings(models.Model):
    closing_day = models.PositiveSmallIntegerField(
        "dia de fechamento",
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    due_day = models.PositiveSmallIntegerField(
        "dia de vencimento",
        default=15,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    updated_at = models.DateTimeField("atualizada em", auto_now=True)

    class Meta:
        verbose_name = "configuração do cartão"
        verbose_name_plural = "configurações do cartão"

    @classmethod
    def load(cls):
        settings, _ = cls.objects.get_or_create(pk=1)
        return settings

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)


class Payment(models.Model):
    class PaymentType(models.TextChoices):
        CASH = "cash", "À vista"
        CARD = "card", "Cartão"

    description = models.CharField("descrição", max_length=160)
    category = models.ForeignKey(
        Category,
        verbose_name="categoria",
        related_name="payments",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        "valor total",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    purchase_date = models.DateField("data da compra")
    payment_type = models.CharField(
        "forma de pagamento",
        max_length=10,
        choices=PaymentType.choices,
        default=PaymentType.CARD,
    )
    installments_count = models.PositiveSmallIntegerField("parcelas", default=1)
    created_at = models.DateTimeField("criado em", auto_now_add=True)
    updated_at = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        ordering = ["-purchase_date", "-created_at"]

    def __str__(self) -> str:
        return self.description

    def clean(self) -> None:
        if self.payment_type == self.PaymentType.CASH:
            self.installments_count = 1
            if self.purchase_date > timezone.localdate():
                raise ValidationError(
                    {"purchase_date": "Pagamentos à vista não podem ter uma data futura."}
                )
            return

        if self.installments_count < 1 or self.installments_count > 15:
            raise ValidationError({"installments_count": "Pagamentos no cartão devem ter de 1 a 15 parcelas."})

    def installment_amounts(self) -> list[Decimal]:
        total_cents = int((self.amount * 100).to_integral_value(rounding=ROUND_HALF_UP))
        installments = 1 if self.payment_type == self.PaymentType.CASH else self.installments_count
        base_cents, extra_cents = divmod(total_cents, installments)

        amounts = []
        for index in range(installments):
            cents = base_cents + (1 if index < extra_cents else 0)
            amounts.append((Decimal(cents) / Decimal("100")).quantize(Decimal("0.01")))
        return amounts


class Installment(models.Model):
    payment = models.ForeignKey(
        Payment,
        verbose_name="pagamento",
        related_name="installments",
        on_delete=models.CASCADE,
    )
    number = models.PositiveSmallIntegerField("número")
    amount = models.DecimalField("valor", max_digits=10, decimal_places=2)
    due_date = models.DateField("vencimento")
    paid_at = models.DateField("paga em", null=True, blank=True)

    class Meta:
        ordering = ["due_date", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "number"],
                name="unique_payment_installment_number",
            )
        ]
        verbose_name = "parcela"
        verbose_name_plural = "parcelas"

    def __str__(self) -> str:
        return f"{self.payment} - {self.number}/{self.payment.installments_count}"
