from django.db import models
from django.urls import path, re_path
from rest_framework.decorators import api_view
from rest_framework.routers import DefaultRouter


@api_view(["GET", "POST"])
def order_list(request):
    return None


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def order_detail(request, pk):
    return None


class InvoiceViewSet:
    pass


router = DefaultRouter()
router.register("invoices", InvoiceViewSet)

urlpatterns = [
    path("orders/", order_list),
    path("orders/<int:pk>/", order_detail),
    re_path(r"^legacy/orders/(?P<pk>[0-9]+)/$", order_detail),
]


class Order(models.Model):
    class Meta:
        db_table = "shop_orders"
