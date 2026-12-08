import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from push_notifications.models import WebPushDevice
from users.models import User

from .models import Notification
from .services import send_in_app_notification


class PushSubscriptionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="member@example.com",
            password="test-password",
        )
        self.subscribe_url = reverse("subscribe-push")
        self.unsubscribe_url = reverse("unsubscribe-push")
        self.subscription = {
            "endpoint": "https://push.example.com/subscription/1",
            "keys": {
                "p256dh": "public-key",
                "auth": "auth-key",
            },
        }

    @override_settings(
        CHANNEL_LAYERS={
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer",
            }
        }
    )
    @patch("notifications.services.WebPushDevice.send_message")
    def test_in_app_notification_is_also_sent_as_push(self, send_message):
        WebPushDevice.objects.create(
            user=self.user,
            registration_id=self.subscription["endpoint"],
            p256dh="public-key",
            auth="auth-key",
            browser="CHROME",
            active=True,
        )

        send_in_app_notification(
            user=self.user,
            event=Notification.Event.PRODUCT_UPDATED,
            title="Article modifié",
            message="Le produit Riz a été modifié.",
        )

        send_message.assert_called_once()

        payload = json.loads(send_message.call_args.args[0])
        self.assertEqual(payload["title"], "Article modifié")
        self.assertEqual(payload["message"], "Le produit Riz a été modifié.")
        self.assertEqual(payload["url"], "/notifications/")

    def test_connected_user_can_save_push_subscription(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.subscribe_url,
            data=json.dumps(self.subscription),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        device = WebPushDevice.objects.get()
        self.assertEqual(device.user, self.user)
        self.assertEqual(device.registration_id, self.subscription["endpoint"])
        self.assertTrue(device.active)

    def test_anonymous_user_cannot_save_push_subscription(self):
        response = self.client.post(
            self.subscribe_url,
            data=json.dumps(self.subscription),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(WebPushDevice.objects.count(), 0)

    def test_subscription_is_not_duplicated(self):
        self.client.force_login(self.user)

        for _ in range(2):
            self.client.post(
                self.subscribe_url,
                data=json.dumps(self.subscription),
                content_type="application/json",
            )

        self.assertEqual(WebPushDevice.objects.count(), 1)

    def test_connected_user_can_remove_push_subscription(self):
        self.client.force_login(self.user)

        WebPushDevice.objects.create(
            user=self.user,
            registration_id=self.subscription["endpoint"],
            p256dh="public-key",
            auth="auth-key",
            browser="CHROME",
            active=True,
        )

        response = self.client.post(
            self.unsubscribe_url,
            data=json.dumps({"endpoint": self.subscription["endpoint"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(WebPushDevice.objects.count(), 0)
