from decimal import Decimal

from catalog.models import Product
from django.db import transaction
from django.utils import timezone
from notifications.services import (
    notify_distribution_closed,
    notify_distribution_opened,
    notify_order_cancelled,
    notify_order_refunded,
)
from orders.models import Distribution, Order, OrderItem, Payment


def mark_order_as_picked_up(order):
    if order.status not in (Order.Status.PAID, Order.Status.READY):
        return False
    order.status = Order.Status.PICKED_UP
    order.picked_up_at = timezone.now()
    order.save()
    return True


def open_distribution(distribution):
    was_active = distribution.is_active
    with transaction.atomic():
        Distribution.objects.exclude(pk=distribution.pk).filter(is_active=True).update(
            is_active=False
        )
        distribution.is_active = True
        distribution.save(update_fields=["is_active"])
        if not was_active:
            notify_distribution_opened(distribution)
    return distribution


def close_distribution(distribution):
    was_active = distribution.is_active
    with transaction.atomic():
        distribution.is_active = False
        distribution.save(update_fields=["is_active"])
        if was_active:
            notify_distribution_closed(distribution)
    return distribution


def create_order_from_cart(user, cart):
    distribution = (
        Distribution.objects.filter(is_active=True).order_by("-starts_at").first()
    )
    if distribution is None or not cart:
        return None

    with transaction.atomic():
        lines = []
        for product_id, quantity in cart.items():
            product = Product.objects.select_for_update().get(
                pk=int(product_id), is_active=True
            )
            quantity = int(quantity)
            if quantity > product.stock:
                return None
            lines.append((product, quantity))

        order = Order.objects.create(user=user, distribution=distribution)
        for product, quantity in lines:
            OrderItem.objects.create(
                order=order,
                product=product,
                quantity=quantity,
                unit_price=product.price,
            )
            product.stock -= quantity
            product.save(update_fields=["stock"])
    return order


def mark_order_as_ready(order):
    if order.status != Order.Status.PAID:
        return False
    order.status = Order.Status.READY
    order.save()
    return True


def can_start_order_payment(order):
    if order.status != Order.Status.PENDING:
        return False
    payment = Payment.objects.filter(order=order).first()
    if payment is not None and payment.status in (
        Payment.Status.SUCCEEDED,
        Payment.Status.REFUNDED,
    ):
        return False
    return True


def collect_order_payment(order, provider="", external_id=""):
    with transaction.atomic():
        # Relu sous verrou : une annulation peut passer après la première lecture du statut.
        current = (
            Order.objects.select_for_update()
            .filter(pk=order.pk, status=Order.Status.PENDING)
            .first()
        )
        if current is None:
            return False

        payment = Payment.objects.filter(order=current).first()
        if payment is not None and payment.status != Payment.Status.FAILED:
            return False

        amount = sum(
            (item.unit_price * item.quantity for item in current.items.all()),
            Decimal("0"),
        )
        now = timezone.now()
        if payment is None:
            Payment.objects.create(
                order=current,
                amount=amount,
                status=Payment.Status.SUCCEEDED,
                provider=provider,
                external_id=external_id,
                paid_at=now,
            )
        else:
            payment.amount = amount
            payment.status = Payment.Status.SUCCEEDED
            payment.provider = provider
            payment.external_id = external_id
            payment.paid_at = now
            payment.save()
        current.status = Order.Status.PAID
        current.save(update_fields=["status", "updated_at"])
        order.status = current.status
    return True


def cancel_order(order):
    if order.status != Order.Status.PENDING:
        return False

    with transaction.atomic():
        current = (
            Order.objects.select_for_update()
            .filter(pk=order.pk, status=Order.Status.PENDING)
            .first()
        )
        if current is None:
            return False

        for item in current.items.order_by("product_id"):
            product = Product.objects.select_for_update().get(pk=item.product_id)
            product.stock += item.quantity
            product.save(update_fields=["stock"])

        order.status = Order.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
    notify_order_cancelled(order)
    return True


def refund_order_payment(order):
    refundable_statuses = (
        Order.Status.PAID,
        Order.Status.READY,
        Order.Status.PICKED_UP,
    )
    with transaction.atomic():
        current = (
            Order.objects.select_for_update()
            .filter(pk=order.pk, status__in=refundable_statuses)
            .first()
        )
        if current is None:
            return False

        payment = (
            Payment.objects.select_for_update()
            .filter(order=current, status=Payment.Status.SUCCEEDED)
            .first()
        )
        if payment is None:
            return False

        for item in current.items.order_by("product_id"):
            product = Product.objects.select_for_update().get(pk=item.product_id)
            product.stock += item.quantity
            product.save(update_fields=["stock"])

        payment.status = Payment.Status.REFUNDED
        payment.save(update_fields=["status"])
        current.status = Order.Status.CANCELLED
        current.save(update_fields=["status", "updated_at"])
        order.status = current.status
    notify_order_refunded(order)
    return True


def fail_order_payment(order, provider="", external_id=""):
    if order.status != Order.Status.PENDING:
        return False

    payment = Payment.objects.filter(order=order).first()
    if payment is not None and payment.status in (
        Payment.Status.SUCCEEDED,
        Payment.Status.REFUNDED,
    ):
        return False

    amount = sum(
        (item.unit_price * item.quantity for item in order.items.all()),
        Decimal("0"),
    )
    with transaction.atomic():
        if payment is None:
            Payment.objects.create(
                order=order,
                amount=amount,
                status=Payment.Status.FAILED,
                provider=provider,
                external_id=external_id,
            )
        else:
            payment.amount = amount
            payment.status = Payment.Status.FAILED
            payment.provider = provider
            payment.external_id = external_id
            payment.paid_at = None
            payment.save()
    return True
