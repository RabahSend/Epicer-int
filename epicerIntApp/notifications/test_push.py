import json

from django.test import TestCase
from django.urls import reverse
from push_notifications.models import WebPushDevice

from users.models import User


class PushSubscriptionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="member@example.com",
            password="test-password",
        )
        self.url = reverse("subscribe-push")
        self.subscription = {
            "endpoint": "https://push.example.com/subscription/1",
            "keys": {
                "p256dh": "public-key",
                "auth": "auth-key",
            },
        }

    def test_connected_user_can_save_push_subscription(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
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
            self.url,
            data=json.dumps(self.subscription),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(WebPushDevice.objects.count(), 0)