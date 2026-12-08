from django.contrib import admin, messages
from django.shortcuts import render
from orders.models import Distribution, Order, OrderItem, Payment
from orders.services import (
    collect_order_payment,
    fail_order_payment,
    mark_order_as_picked_up,
    mark_order_as_ready,
    refund_order_payment,
)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1


class PaymentInline(admin.StackedInline):
    model = Payment
    extra = 0


@admin.register(Distribution)
class DistributionAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "location", "is_active")
    list_filter = ("is_active",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "amount", "status", "paid_at")
    list_filter = ("status",)


@admin.action(description="Encaisser le paiement")
def collect_payment(modeladmin, request, queryset):
    if queryset.count() != 1:
        messages.error(
            request, "Sélectionne une seule commande pour encaisser son paiement."
        )
        return None
    order = queryset.get()
    if request.POST.get("apply"):
        provider = request.POST.get("provider", "")
        external_id = request.POST.get("external_id", "")
        if collect_order_payment(order, provider=provider, external_id=external_id):
            messages.success(request, f"La commande n°{order.pk} est payée.")
        else:
            messages.error(
                request, f"La commande n°{order.pk} ne peut pas être encaissée."
            )
        return None
    return render(
        request,
        "admin/orders/collect_payment.html",
        {"orders": queryset, "title": "Encaisser le paiement"},
    )


@admin.action(description="Enregistrer l'échec du paiement")
def fail_payment(modeladmin, request, queryset):
    if queryset.count() != 1:
        messages.error(
            request,
            "Sélectionne une seule commande pour enregistrer l'échec de son paiement.",
        )
        return None
    order = queryset.get()
    if request.POST.get("apply"):
        provider = request.POST.get("provider", "")
        external_id = request.POST.get("external_id", "")
        if fail_order_payment(order, provider=provider, external_id=external_id):
            messages.success(
                request,
                f"L'échec du paiement de la commande n°{order.pk} est enregistré.",
            )
        else:
            messages.error(
                request,
                f"L'échec du paiement de la commande n°{order.pk} ne peut pas être enregistré.",
            )
        return None
    return render(
        request,
        "admin/orders/fail_payment.html",
        {"orders": queryset, "title": "Enregistrer l'échec du paiement"},
    )


@admin.action(description="Rembourser le paiement")
def refund_payment(modeladmin, request, queryset):
    if queryset.count() != 1:
        messages.error(
            request, "Sélectionne une seule commande pour rembourser son paiement."
        )
        return None
    order = queryset.get()
    if request.POST.get("apply"):
        if refund_order_payment(order):
            messages.success(
                request, f"Le paiement de la commande n°{order.pk} est remboursé."
            )
        else:
            messages.error(
                request,
                f"Le paiement de la commande n°{order.pk} ne peut pas être remboursé.",
            )
        return None
    return render(
        request,
        "admin/orders/refund_payment.html",
        {"orders": queryset, "title": "Rembourser le paiement"},
    )


@admin.action(description="Marquer comme prête à récupérer")
def mark_as_ready(modeladmin, request, queryset):
    for order in queryset:
        if mark_order_as_ready(order):
            messages.success(
                request, f"La commande n°{order.pk} est prête à récupérer."
            )
        else:
            messages.error(
                request,
                f"La commande n°{order.pk} ne peut pas être marquée comme prête.",
            )


@admin.action(description="Marquer comme récupérée")
def mark_as_picked_up(modeladmin, request, queryset):
    for order in queryset:
        if mark_order_as_picked_up(order):
            messages.success(request, f"La commande n°{order.pk} est récupérée.")
        else:
            messages.error(
                request, f"La commande n°{order.pk} ne peut pas être récupérée."
            )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "distribution",
        "products",
        "status",
        "created_at",
        "picked_up_at",
    )
    list_filter = ("status",)
    actions = [
        collect_payment,
        fail_payment,
        refund_payment,
        mark_as_ready,
        mark_as_picked_up,
    ]
    inlines = [OrderItemInline, PaymentInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("items__product")

    @admin.display(description="Produits")
    def products(self, order):
        return ", ".join(
            f"{item.product.name} x {item.quantity}" for item in order.items.all()
        )
