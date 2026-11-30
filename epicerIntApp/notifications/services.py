from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

from .models import Notification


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

    return notification