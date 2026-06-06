from django.urls import include, path
from rest_framework.routers import DefaultRouter

from payments.views import (
    CardSettingsView,
    CategoryViewSet,
    DashboardView,
    InstallmentViewSet,
    MonthlySummaryView,
    PaymentViewSet,
)


router = DefaultRouter()
router.register("payments", PaymentViewSet, basename="payment")
router.register("categories", CategoryViewSet, basename="category")
router.register("installments", InstallmentViewSet, basename="installment")

urlpatterns = [
    path("api/", include(router.urls)),
    path("api/dashboard/", DashboardView.as_view(), name="dashboard"),
    path("api/monthly-summary/", MonthlySummaryView.as_view(), name="monthly-summary"),
    path("api/card-settings/", CardSettingsView.as_view(), name="card-settings"),
]
