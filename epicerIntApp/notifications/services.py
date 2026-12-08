import json
import sys
import threading

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.mail import EmailMessage
from django.db import close_old_connections, connections, transaction
from django.utils import timezone
from notifications.models import Notification
from orders.models import Order
from push_notifications.models import WebPushDevice
from users.models import User


def send_in_app_notification(*, user, event, title, message):
    notification = Notification.objects.create(
        user=user,
        event=event,
        channel=Notification.Channel.IN_APP,
        title=title,
        message=message,
    )

    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        f"notifications_{user.pk}",
        {
            "type": "notification.message",
            "title": title,
            "message": message,
        },
    )

    notification.sent_at = timezone.now()
    notification.save(update_fields=["sent_at"])
    payload = json.dumps(
        {
            "title": title,
            "message": message,
            "url": "/notifications/",
        }
    )

    devices = WebPushDevice.objects.filter(
        user=user,
        active=True,
    )

    for device in devices:
        device.send_message(payload)

    return notification


def notify_product_added(product):
    """Prépare l'envoi lorsqu'un nouvel article actif est ajouté."""
    if not product.is_active or product.pk is None:
        return []

    if "test" in sys.argv:
        return _deliver_product_added(product)

    product_id = product.pk
    transaction.on_commit(
        lambda: threading.Thread(
            target=_deliver_product_added_by_id,
            args=(product_id,),
            name=f"notify-new-product-{product_id}",
            daemon=True,
        ).start()
    )
    return []


def _deliver_product_added_by_id(product_id):
    close_old_connections()
    try:
        from catalog.models import Product

        try:
            product = Product.objects.select_related("category").get(pk=product_id)
        except Product.DoesNotExist:
            return

        if product.is_active:
            _deliver_product_added(product)
    finally:
        connections.close_all()


def _deliver_product_added(product):
    users = list(members_with_active_subscription())
    event = Notification.Event.PRODUCT_ADDED
    title = _clip(f"Nouvel article : {product.name}")
    message = _product_message(
        "Un nouvel article est disponible dans le catalogue Epicer'INT.",
        product,
    )

    email_notifications = _email_users(
        users,
        event,
        title,
        message,
    )

    for user in users:
        send_in_app_notification(
            user=user,
            event=event,
            title=title,
            message=message,
        )

    return email_notifications


def notify_product_updated(product):
    """Prépare l'envoi aux cotisants actifs après l'enregistrement du produit.

    L'envoi part dans un thread une fois la transaction validée, pour que
    la page d'administration revienne sans attendre les e-mails.
    Les tests restent dans la requête afin de pouvoir vérifier les envois.
    """
    if not product.is_active or product.pk is None:
        return []

    if "test" in sys.argv:
        return _deliver_product_update(product)

    product_id = product.pk
    transaction.on_commit(
        lambda: threading.Thread(
            target=_deliver_product_update_by_id,
            args=(product_id,),
            name=f"notify-product-{product_id}",
            daemon=True,
        ).start()
    )
    return []


def _deliver_product_update_by_id(product_id):
    close_old_connections()
    try:
        from catalog.models import Product

        try:
            product = Product.objects.select_related("category").get(pk=product_id)
        except Product.DoesNotExist:
            return
        if product.is_active:
            _deliver_product_update(product)
    finally:
        connections.close_all()


def _deliver_product_update(product):
    users = list(members_with_active_subscription())
    event = Notification.Event.PRODUCT_UPDATED
    title = _clip(f"Article modifié : {product.name}")
    message = _product_message(
        "Un article du catalogue Epicer'INT a été modifié.",
        product,
    )

    email_notifications = _email_users(
        users,
        event,
        title,
        message,
    )

    for user in users:
        send_in_app_notification(
            user=user,
            event=event,
            title=title,
            message=message,
        )

    return email_notifications


def notify_distribution_opened(distribution):
    """Prépare l'e-mail aux cotisants actifs lorsqu'une distribution est ouverte.

    L'envoi part dans un thread une fois la transaction validée, pour que
    la page revienne sans attendre les e-mails.
    Les tests restent dans la requête afin de pouvoir vérifier les envois.
    """
    if distribution.pk is None:
        return []

    if "test" in sys.argv:
        return _deliver_distribution_opened(distribution)

    distribution_id = distribution.pk
    transaction.on_commit(
        lambda: threading.Thread(
            target=_deliver_distribution_opened_by_id,
            args=(distribution_id,),
            name=f"notify-distribution-opened-{distribution_id}",
            daemon=True,
        ).start()
    )
    return []


def _deliver_distribution_opened_by_id(distribution_id):
    close_old_connections()
    try:
        from orders.models import Distribution

        try:
            distribution = Distribution.objects.get(pk=distribution_id)
        except Distribution.DoesNotExist:
            return
        _deliver_distribution_opened(distribution)
    finally:
        connections.close_all()


def _deliver_distribution_opened(distribution):
    lines = [
        "Une distribution Epicer'INT est ouverte. Vous pouvez passer commande.",
        "",
        *_distribution_lines(distribution),
    ]
    return _email_users(
        members_with_active_subscription(),
        Notification.Event.DISTRIBUTION_OPENED,
        "Distribution ouverte",
        "\n".join(lines),
    )


def notify_distribution_closed(distribution):
    """Prépare l'e-mail aux cotisants actifs lorsqu'une distribution est fermée.

    L'envoi part dans un thread une fois la transaction validée, pour que
    la page revienne sans attendre les e-mails.
    Les tests restent dans la requête afin de pouvoir vérifier les envois.
    """
    if distribution.pk is None:
        return []

    if "test" in sys.argv:
        return _deliver_distribution_closed(distribution)

    distribution_id = distribution.pk
    transaction.on_commit(
        lambda: threading.Thread(
            target=_deliver_distribution_closed_by_id,
            args=(distribution_id,),
            name=f"notify-distribution-closed-{distribution_id}",
            daemon=True,
        ).start()
    )
    return []


def _deliver_distribution_closed_by_id(distribution_id):
    close_old_connections()
    try:
        from orders.models import Distribution

        try:
            distribution = Distribution.objects.get(pk=distribution_id)
        except Distribution.DoesNotExist:
            return
        _deliver_distribution_closed(distribution)
    finally:
        connections.close_all()


def _deliver_distribution_closed(distribution):
    lines = [
        "Une distribution Epicer'INT est fermée. "
        "Il n'est plus possible de commander pour cette distribution.",
        "",
        *_distribution_lines(distribution),
    ]
    return _email_users(
        members_with_active_subscription(),
        Notification.Event.DISTRIBUTION_CLOSED,
        "Distribution fermée",
        "\n".join(lines),
    )


def send_distribution_reminder(distribution):
    """E-mail le rappel aux membres qui ont une commande non annulée."""
    lines = [
        "Rappel : une distribution Epicer'INT est prévue.",
        "",
        *_distribution_lines(distribution),
        "",
        "Vous avez une commande non annulée pour cette distribution.",
    ]
    return _email_users(
        distribution_reminder_recipients(distribution),
        Notification.Event.DISTRIBUTION_REMINDER,
        "Rappel de distribution",
        "\n".join(lines),
    )


def notify_order_cancelled(order):
    """E-mail au membre que sa commande en attente est annulée."""
    return _email_users(
        _order_recipient(order),
        Notification.Event.ORDER_CANCELLED,
        f"Commande n°{order.pk} annulée",
        _order_message("Votre commande Epicer'INT a été annulée.", order),
    )


def notify_order_refunded(order):
    """E-mail au membre que son paiement est remboursé et sa commande annulée."""
    amount = order.payment.amount
    return _email_users(
        _order_recipient(order),
        Notification.Event.PAYMENT_REFUNDED,
        f"Paiement remboursé : commande n°{order.pk}",
        _order_message(
            "Le paiement de votre commande Epicer'INT a été remboursé. La commande est annulée.",
            order,
            amount=amount,
        ),
    )


def members_with_active_subscription():
    return User.objects.filter(is_member=True).exclude(email="").order_by("email")


def distribution_reminder_recipients(distribution):
    user_ids = (
        Order.objects.filter(distribution=distribution, user__is_member=True)
        .exclude(status=Order.Status.CANCELLED)
        .values_list("user_id", flat=True)
        .distinct()
    )
    return User.objects.filter(pk__in=user_ids).exclude(email="").order_by("email")


def _order_recipient(order):
    return User.objects.filter(pk=order.user_id).exclude(email="").order_by("email")


def _order_message(intro, order, amount=None):
    when = timezone.localtime(order.distribution.starts_at).strftime("%d/%m/%Y %H:%M")
    lines = [
        intro,
        "",
        f"Commande n°{order.pk}",
        f"Distribution : {when}",
    ]
    if amount is not None:
        lines.append(f"Montant : {amount:.2f} €")
    return "\n".join(lines)


def _distribution_lines(distribution):
    when = timezone.localtime(distribution.starts_at).strftime("%d/%m/%Y %H:%M")
    location = distribution.location.strip() if distribution.location else "non précisé"
    lines = [
        f"Début : {when}",
        f"Lieu : {location}",
    ]
    if distribution.ends_at:
        end = timezone.localtime(distribution.ends_at).strftime("%d/%m/%Y %H:%M")
        lines.append(f"Fin : {end}")
    return lines


def _product_message(intro, product):
    lines = [
        intro,
        "",
        product.name,
        f"Catégorie : {product.category}",
        f"Prix : {product.price:.2f} €",
    ]
    description = (product.description or "").strip()
    if description:
        lines.extend(["", description])
    return "\n".join(lines)


def _email_users(users, event, title, message):
    notifications = []
    for user in users:
        EmailMessage(
            subject=title,
            body=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        ).send(fail_silently=False)
        notifications.append(
            Notification.objects.create(
                user=user,
                event=event,
                channel=Notification.Channel.EMAIL,
                title=title,
                message=message,
                sent_at=timezone.now(),
            )
        )
    return notifications


def _clip(title):
    return title[:200]
