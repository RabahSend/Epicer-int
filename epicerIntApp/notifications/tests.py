from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, override_settings

from users.models import User

from .consumers import NotificationConsumer


@override_settings(
    CHANNEL_LAYERS={
        "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
    }
)
class NotificationConsumerTests(SimpleTestCase):
    async def test_connected_user_can_open_websocket(self):
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notifications/",
        )
        communicator.scope["user"] = User(id=1, email="member@example.com")

        connected, _ = await communicator.connect()

        self.assertTrue(connected)
        await communicator.disconnect()

    async def test_anonymous_user_is_rejected(self):
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notifications/",
        )
        communicator.scope["user"] = AnonymousUser()

        connected, _ = await communicator.connect()

        self.assertFalse(connected)

    async def test_connected_user_receives_notification(self):
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notifications/",
        )
        communicator.scope["user"] = User(id=1, email="member@example.com")

        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            "notifications_1",
            {
                "type": "notification.message",
                "title": "Commande prête",
                "message": "Votre commande peut être récupérée.",
            },
        )

        response = await communicator.receive_json_from()

        self.assertEqual(
            response,
            {
                "title": "Commande prête",
                "message": "Votre commande peut être récupérée.",
            },
        )
        await communicator.disconnect()
