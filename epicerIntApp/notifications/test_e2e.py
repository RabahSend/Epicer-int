import os
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import ChannelsLiveServerTestCase, live
from django.db.backends.base.creation import TEST_DATABASE_PREFIX
from django.test import tag
from django.urls import reverse

from users.models import User


def use_test_database():
    """Le serveur Daphne est un autre processus.

    Après un fork, Django a déjà renommé la base en test_...
    La préparation de Channels ajouterait un second préfixe.
    """
    from django.conf import settings
    from django.db import connections

    connections.close_all()
    database = settings.DATABASES["default"]
    name = database["NAME"]
    test_name = database["TEST"]["NAME"]
    if test_name:
        database["NAME"] = test_name
    elif not str(name).startswith(TEST_DATABASE_PREFIX):
        database["NAME"] = TEST_DATABASE_PREFIX + name


@tag("e2e")
class NotificationEndToEndTests(ChannelsLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        live.set_database_connection = use_test_database
        super().setUpClass()
        from playwright.sync_api import expect, sync_playwright

        cls.expect = expect
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    def setUp(self):
        self.page = self.browser.new_page()

    def tearDown(self):
        self.page.close()

    def test_member_sees_notification_toast(self):
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )

        self.page.goto(self.live_server_url + reverse("login"))
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        with self.page.expect_websocket(
            lambda socket: socket.url.endswith("/ws/notifications/")
        ):
            self.page.get_by_role("button", name="Se connecter").click()
        self.expect(
            self.page.get_by_role("button", name="Déconnexion")
        ).to_be_visible()

        expected = "Article modifié : Le riz est de nouveau disponible."
        toast = self.page.get_by_text(expected).first
        for _ in range(8):
            self.send_notification(member.pk)
            try:
                self.expect(toast).to_be_visible(timeout=1000)
                return
            except AssertionError:
                pass
        self.expect(toast).to_be_visible()

    def send_notification(self, user_id):
        def send():
            async_to_sync(get_channel_layer().group_send)(
                f"notifications_{user_id}",
                {
                    "type": "notification.message",
                    "title": "Article modifié",
                    "message": "Le riz est de nouveau disponible.",
                },
            )

        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(send).result()
