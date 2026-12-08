from django.test import TestCase
from django.urls import reverse
from users.models import User

from .models import Notification


class NotificationPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
        )
        self.other_user = User.objects.create_user(
            email="autre@example.com",
            password="secure-test-password",
        )

    def test_login_is_required(self):
        response = self.client.get(reverse("notifications"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('notifications')}",
        )

    def test_page_displays_only_user_in_app_notifications(self):
        Notification.objects.create(
            user=self.user,
            event=Notification.Event.PRODUCT_UPDATED,
            channel=Notification.Channel.IN_APP,
            title="Notification visible",
            message="Cette notification doit être affichée.",
        )
        Notification.objects.create(
            user=self.user,
            event=Notification.Event.PRODUCT_UPDATED,
            channel=Notification.Channel.EMAIL,
            title="Notification par e-mail",
            message="Cette notification ne doit pas être affichée.",
        )
        Notification.objects.create(
            user=self.other_user,
            event=Notification.Event.PRODUCT_UPDATED,
            channel=Notification.Channel.IN_APP,
            title="Notification d'un autre utilisateur",
            message="Cette notification ne doit pas être affichée.",
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notification visible")
        self.assertNotContains(response, "Notification par e-mail")
        self.assertNotContains(
            response,
            "Notification d'un autre utilisateur",
        )
