from django.db.models import Count
from django.db.models.deletion import ProtectedError
from rest_framework import mixins, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CardSettings, Category, Installment, Payment
from .serializers import (
    CardSettingsSerializer,
    CategorySerializer,
    InstallmentSerializer,
    PaymentSerializer,
)
from .services import build_monthly_summary


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("category").prefetch_related("installments")
    serializer_class = PaymentSerializer


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.annotate(payments_count=Count("payments"))
    serializer_class = CategorySerializer

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"detail": "Esta categoria está vinculada a pagamentos e não pode ser removida."},
                status=status.HTTP_400_BAD_REQUEST,
            )


class InstallmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Installment.objects.select_related("payment")
    serializer_class = InstallmentSerializer
    http_method_names = ["get", "patch", "head", "options"]


class CardSettingsView(APIView):
    def get(self, request):
        return Response(CardSettingsSerializer(CardSettings.load()).data)

    def put(self, request):
        settings = CardSettings.load()
        serializer = CardSettingsSerializer(settings, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def patch(self, request):
        settings = CardSettings.load()
        serializer = CardSettingsSerializer(settings, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MonthlySummaryView(APIView):
    def get(self, request):
        payments = (
            Payment.objects.select_related("category")
            .prefetch_related("installments")
            .order_by("purchase_date", "created_at")
        )
        return Response(build_monthly_summary(payments))


class DashboardView(APIView):
    def get(self, request):
        payments = (
            Payment.objects.select_related("category")
            .prefetch_related("installments")
            .order_by("purchase_date", "created_at")
        )
        return Response(
            {
                "payments": PaymentSerializer(payments, many=True).data,
                "monthly_summary": build_monthly_summary(payments),
                "categories": CategorySerializer(
                    Category.objects.annotate(payments_count=Count("payments")),
                    many=True,
                ).data,
                "card_settings": CardSettingsSerializer(CardSettings.load()).data,
            }
        )
