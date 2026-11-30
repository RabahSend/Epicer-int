from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase, override_settings

from users.models import User

from .consumers import NotificationConsumer
from .models import Notification
from .services import send_in_app_notification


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

        @override_settings(
    CHANNEL_LAYERS={
        "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
    }
)
class NotificationServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
        )

    def test_send_in_app_notification_creates_and_sends_notification(self):
        channel_layer = get_channel_layer()
        channel_name = async_to_sync(channel_layer.new_channel)()

        async_to_sync(channel_layer.group_add)(
            f"notifications_{self.user.pk}",
            channel_name,
        )

        notification = send_in_app_notification(
            user=self.user,
            event=Notification.Event.PRODUCT_ADDED,
            title="Nouveau produit",
            message="Du riz vient d’être ajouté.",
        )

        event = async_to_sync(channel_layer.receive)(channel_name)

        self.assertEqual(notification.user, self.user)
        self.assertEqual(notification.event, Notification.Event.PRODUCT_ADDED)
        self.assertEqual(notification.channel, Notification.Channel.IN_APP)
        self.assertIsNotNone(notification.sent_at)
        self.assertEqual(event["type"], "notification.message")
        self.assertEqual(event["title"], "Nouveau produit")
        self.assertEqual(event["message"], "Du riz vient d’être ajouté.")
