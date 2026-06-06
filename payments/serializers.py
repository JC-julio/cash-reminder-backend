from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import CardSettings, Category, Installment, Payment
from .services import installment_status, payment_timeline_entries, rebuild_installments


class CategorySerializer(serializers.ModelSerializer):
    payments_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "color", "payments_count", "created_at"]
        read_only_fields = ["id", "payments_count", "created_at"]


class CardSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CardSettings
        fields = ["closing_day", "due_day", "updated_at"]
        read_only_fields = ["updated_at"]


class InstallmentSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    paid = serializers.BooleanField(write_only=True, required=False)
    payment_description = serializers.CharField(source="payment.description", read_only=True)

    class Meta:
        model = Installment
        fields = [
            "id",
            "payment",
            "payment_description",
            "number",
            "amount",
            "due_date",
            "paid_at",
            "paid",
            "status",
        ]
        read_only_fields = [
            "id",
            "payment",
            "payment_description",
            "number",
            "amount",
            "due_date",
            "paid_at",
            "status",
        ]

    def get_status(self, installment):
        return installment_status(installment)

    def update(self, instance, validated_data):
        paid = validated_data.pop("paid", None)
        if paid is not None:
            instance.paid_at = timezone.localdate() if paid else None
            instance.save(update_fields=["paid_at"])
        return instance


class PaymentSerializer(serializers.ModelSerializer):
    installment_preview = serializers.SerializerMethodField()
    category = CategorySerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        source="category",
        queryset=Category.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    first_due_date = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "description",
            "category",
            "category_id",
            "amount",
            "purchase_date",
            "payment_type",
            "installments_count",
            "first_due_date",
            "installment_preview",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "first_due_date", "installment_preview", "created_at", "updated_at"]

    def validate(self, attrs):
        payment_type = attrs.get(
            "payment_type",
            getattr(self.instance, "payment_type", Payment.PaymentType.CARD),
        )
        purchase_date = attrs.get(
            "purchase_date",
            getattr(self.instance, "purchase_date", None),
        )
        installments_count = attrs.get(
            "installments_count",
            getattr(self.instance, "installments_count", 1),
        )

        if payment_type == Payment.PaymentType.CASH:
            attrs["installments_count"] = 1
            if purchase_date and purchase_date > timezone.localdate():
                raise serializers.ValidationError(
                    {"purchase_date": "Pagamentos à vista não podem ter uma data futura."}
                )
        elif installments_count < 1 or installments_count > 15:
            raise serializers.ValidationError({"installments_count": "Use de 1 a 15 parcelas."})

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        payment = super().create(validated_data)
        rebuild_installments(payment)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        schedule_fields = {"amount", "purchase_date", "payment_type", "installments_count"}
        schedule_changed = any(
            field in validated_data and validated_data[field] != getattr(instance, field)
            for field in schedule_fields
        )
        has_manually_paid_installments = (
            instance.payment_type == Payment.PaymentType.CARD
            and instance.installments.filter(paid_at__isnull=False).exists()
        )
        if schedule_changed and has_manually_paid_installments:
            raise serializers.ValidationError(
                "Não é possível alterar o parcelamento depois de marcar uma parcela como paga."
            )

        payment = super().update(instance, validated_data)
        if schedule_changed:
            rebuild_installments(payment)
        return payment

    def get_installment_preview(self, payment: Payment):
        return payment_timeline_entries(payment)

    def get_first_due_date(self, payment: Payment):
        installment = payment.installments.first()
        return installment.due_date if installment else None
