import json
from datetime import datetime
from decimal import Decimal

from catalog.models import Category, Product
from catalog.services import import_products_from_json
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from notifications.models import Notification
from orders.models import Distribution, Order, Payment
from orders.services import cancel_order, create_order_from_cart, refund_order_payment
from users.models import User


@override_settings(
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
)
class EmailNotificationTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Féculents")
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        self.member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.other_member = User.objects.create_user(
            email="autre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.visitor = User.objects.create_user(
            email="visiteur@example.com",
            password="secure-test-password",
            is_member=False,
        )
        self.client.force_login(self.admin)

    def test_admin_add_of_an_active_product_notifies_active_members(self):
        response = self.client.post(
            reverse("admin:catalog_product_add"),
            self.product_form(),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        self.assertTrue(Product.objects.get(name="Riz").is_active)

        notifications = Notification.objects.all()

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(notifications.count(), 4)
        self.assertEqual(
            notifications.filter(channel=Notification.Channel.EMAIL).count(),
            2,
        )
        self.assertEqual(
            notifications.filter(channel=Notification.Channel.IN_APP).count(),
            2,
        )
        self.assertEqual(
            notifications.filter(event=Notification.Event.PRODUCT_ADDED).count(),
            4,
        )
        self.assertEqual(mail.outbox[0].subject, "Nouvel article : Riz")
        self.assertIn("Un nouvel article est disponible", mail.outbox[0].body)

    def test_admin_add_of_an_inactive_product_does_not_email(self):
        form = self.product_form()
        form.pop("is_active")

        response = self.client.post(reverse("admin:catalog_product_add"), form)

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        self.assertFalse(Product.objects.get(name="Riz").is_active)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_admin_update_of_an_active_product_emails_active_members(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            description="Riz basmati",
            price="2.50",
            stock=4,
            is_active=True,
        )

        response = self.client.post(
            reverse("admin:catalog_product_change", args=[product.pk]),
            self.product_form(name="Riz complet", price="3.00"),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        notifications = Notification.objects.all()
        self.assertEqual(notifications.count(), 4)
        self.assertEqual(
            notifications.filter(channel=Notification.Channel.EMAIL).count(),
            2,
        )
        self.assertEqual(
            notifications.filter(channel=Notification.Channel.IN_APP).count(),
            2,
        )
        email_notification = notifications.filter(
            channel=Notification.Channel.EMAIL
        ).first()
        self.assertEqual(
            email_notification.event,
            Notification.Event.PRODUCT_UPDATED,
        )
        self.assertIsNotNone(email_notification.sent_at)
        self.assertEqual(mail.outbox[0].subject, "Article modifié : Riz complet")
        self.assertIn("3.00 €", mail.outbox[0].body)

    def test_cancellation_emails_the_buyer_and_a_stock_edit_emails_members(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            description="Riz basmati",
            price="2.50",
            stock=4,
            is_active=True,
        )
        Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
            is_active=True,
        )

        order = create_order_from_cart(self.member, {str(product.pk): 1})

        self.assertIsNotNone(order)
        product.refresh_from_db()
        self.assertEqual(product.stock, 3)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

        self.assertTrue(cancel_order(order))
        product.refresh_from_db()
        self.assertEqual(product.stock, 4)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.member.email])
        cancelled = Notification.objects.get()
        self.assertEqual(cancelled.event, Notification.Event.ORDER_CANCELLED)
        self.assertEqual(cancelled.channel, Notification.Channel.EMAIL)
        self.assertEqual(cancelled.user, self.member)
        self.assertIsNotNone(cancelled.sent_at)

        response = self.client.post(
            reverse("admin:catalog_product_change", args=[product.pk]),
            self.product_form(stock=9),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        product.refresh_from_db()
        self.assertEqual(product.stock, 9)
        self.assertEqual(Notification.objects.count(), 5)
        self.assertEqual(
            Notification.objects.filter(
                event=Notification.Event.PRODUCT_UPDATED
            ).count(),
            4,
        )

    def test_refund_restocks_and_emails_the_buyer(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            price="2.50",
            stock=4,
            is_active=True,
        )
        Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
            is_active=True,
        )
        order = create_order_from_cart(self.member, {str(product.pk): 1})
        order.status = Order.Status.PAID
        order.save(update_fields=["status", "updated_at"])
        Payment.objects.create(
            order=order,
            amount=Decimal("2.50"),
            status=Payment.Status.SUCCEEDED,
        )

        self.assertTrue(refund_order_payment(order))

        product.refresh_from_db()
        self.assertEqual(product.stock, 4)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.member.email])
        self.assertEqual(
            mail.outbox[0].subject, f"Paiement remboursé : commande n°{order.pk}"
        )
        self.assertIn("2.50 €", mail.outbox[0].body)
        refunded = Notification.objects.get()
        self.assertEqual(refunded.event, Notification.Event.PAYMENT_REFUNDED)
        self.assertEqual(refunded.channel, Notification.Channel.EMAIL)
        self.assertEqual(refunded.user, self.member)
        self.assertIsNotNone(refunded.sent_at)
        self.assertFalse(refund_order_payment(order))
        self.assertEqual(len(mail.outbox), 1)

    def test_saving_an_active_product_without_changes_does_not_email(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            description="Riz basmati",
            price="2.50",
            stock=4,
            is_active=True,
        )

        response = self.client.post(
            reverse("admin:catalog_product_change", args=[product.pk]),
            self.product_form(),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_updating_an_inactive_product_does_not_email(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            description="Riz basmati",
            price="2.50",
            stock=4,
            is_active=False,
        )

        response = self.client.post(
            reverse("admin:catalog_product_change", args=[product.pk]),
            self.product_form(name="Riz long", is_active=False),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        self.assertEqual(len(mail.outbox), 0)

    def test_activating_a_product_sends_an_update_email(self):
        product = Product.objects.create(
            name="Riz",
            category=self.category,
            description="Riz basmati",
            price="2.50",
            stock=4,
            is_active=False,
        )

        response = self.client.post(
            reverse("admin:catalog_product_change", args=[product.pk]),
            self.product_form(),
        )

        self.assertRedirects(response, reverse("admin:catalog_product_changelist"))
        self.assertEqual(Notification.objects.count(), 4)
        self.assertEqual(
            Notification.objects.first().event,
            Notification.Event.PRODUCT_UPDATED,
        )

    def test_creating_a_product_outside_the_admin_does_not_email(self):
        Product.objects.create(
            name="Riz",
            category=self.category,
            price="2.50",
            stock=4,
            is_active=True,
        )

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_json_import_emails_for_a_real_change_only(self):
        created = import_products_from_json(
            json.dumps([self.json_product(is_active=False)])
        )

        self.assertEqual(created, {"created": 1, "updated": 0})
        self.assertEqual(len(mail.outbox), 0)

        added = import_products_from_json(
            json.dumps([self.json_product(is_active=True)])
        )

        self.assertEqual(added, {"created": 0, "updated": 1})
        self.assertEqual(Notification.objects.count(), 4)
        self.assertEqual(
            Notification.objects.first().event,
            Notification.Event.PRODUCT_UPDATED,
        )

        same = import_products_from_json(
            json.dumps([self.json_product(is_active=True)])
        )

        self.assertEqual(same, {"created": 0, "updated": 1})
        self.assertEqual(len(mail.outbox), 2)

        imported = import_products_from_json(
            json.dumps([self.json_product(name="Pâtes", is_active=True)])
        )

        self.assertEqual(imported, {"created": 1, "updated": 0})
        self.assertEqual(
            Notification.objects.filter(
                event=Notification.Event.PRODUCT_ADDED,
            ).count(),
            4,
        )
        self.assertEqual(len(mail.outbox), 4)

    def product_form(self, **overrides):
        data = {
            "name": "Riz",
            "category": self.category.pk,
            "description": "Riz basmati",
            "price": "2.50",
            "stock": 4,
            "is_active": "on",
            "_save": "Save",
        }
        data.update(overrides)
        if data.get("is_active") is False:
            data.pop("is_active")
        return data

    def json_product(self, **overrides):
        data = {
            "name": "Riz",
            "category": "Féculents",
            "price": "2.50",
            "description": "Riz basmati",
            "stock": 4,
            "is_active": True,
        }
        data.update(overrides)
        return data


class DistributionReminderTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="secure-test-password",
            is_staff=True,
        )
        self.member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.picked_up_member = User.objects.create_user(
            email="retire@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.cancelled_member = User.objects.create_user(
            email="annule@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.other_distribution_member = User.objects.create_user(
            email="autre-distribution@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.former_member = User.objects.create_user(
            email="ancien@example.com",
            password="secure-test-password",
            is_member=False,
        )
        self.distribution = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 26, 10, 0),
            ends_at=self.aware(2026, 10, 26, 12, 0),
            location="C206",
            is_active=True,
        )
        self.other_distribution = Distribution.objects.create(
            starts_at=self.aware(2026, 11, 2, 10, 0),
            location="C207",
        )
        Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=Order.Status.PENDING,
        )
        Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=Order.Status.PAID,
        )
        Order.objects.create(
            user=self.picked_up_member,
            distribution=self.distribution,
            status=Order.Status.PICKED_UP,
        )
        Order.objects.create(
            user=self.cancelled_member,
            distribution=self.distribution,
            status=Order.Status.CANCELLED,
        )
        Order.objects.create(
            user=self.other_distribution_member,
            distribution=self.other_distribution,
            status=Order.Status.PAID,
        )
        Order.objects.create(
            user=self.former_member,
            distribution=self.distribution,
            status=Order.Status.PAID,
        )

    def test_admin_sends_one_reminder_per_member_with_a_live_order(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("distributions"))

        self.assertContains(response, "Envoyer le rappel")

        response = self.client.post(
            reverse("distribution_remind", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("distributions"))
        self.assertContains(
            response,
            "Rappel envoyé à 2 membres pour la distribution du 26/10/2026 10:00.",
        )
        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            ["membre@example.com", "retire@example.com"],
        )
        self.assertTrue(
            all(message.subject == "Rappel de distribution" for message in mail.outbox)
        )
        self.assertIn("Début : 26/10/2026 10:00", mail.outbox[0].body)
        self.assertIn("Lieu : C206", mail.outbox[0].body)
        self.assertIn("Fin : 26/10/2026 12:00", mail.outbox[0].body)
        notifications = Notification.objects.order_by("user__email")
        self.assertEqual(
            list(notifications.values_list("user__email", flat=True)),
            [
                "membre@example.com",
                "retire@example.com",
            ],
        )
        self.assertTrue(
            all(
                notification.channel == Notification.Channel.EMAIL
                for notification in notifications
            )
        )
        self.assertTrue(
            all(
                notification.event == Notification.Event.DISTRIBUTION_REMINDER
                for notification in notifications
            )
        )
        self.assertTrue(
            all(notification.sent_at is not None for notification in notifications)
        )

    def test_reminder_without_a_live_order_sends_nothing(self):
        Order.objects.filter(distribution=self.distribution).update(
            status=Order.Status.CANCELLED
        )
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("distribution_remind", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertContains(response, "Aucun rappel envoyé")
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_member_cannot_send_a_reminder(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse("distribution_remind", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("home"))
        self.assertContains(response, "Cette page est réservée aux administrateurs.")
        self.assertEqual(len(mail.outbox), 0)

    def aware(self, year, month, day, hour, minute):
        return timezone.make_aware(
            datetime(year, month, day, hour, minute),
            timezone.get_current_timezone(),
        )


class DistributionOpenCloseEmailTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="secure-test-password",
            is_staff=True,
        )
        self.member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.other_member = User.objects.create_user(
            email="autre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.visitor = User.objects.create_user(
            email="visiteur@example.com",
            password="secure-test-password",
            is_member=False,
        )
        self.distribution = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 26, 10, 0),
            ends_at=self.aware(2026, 10, 26, 12, 0),
            location="C206",
            is_active=False,
        )

    def test_opening_emails_active_members(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("distribution_open", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("distributions"))
        self.assertContains(response, "La distribution est ouverte.")
        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            ["autre@example.com", "membre@example.com"],
        )
        self.assertTrue(
            all(message.subject == "Distribution ouverte" for message in mail.outbox)
        )
        self.assertIn("Vous pouvez passer commande.", mail.outbox[0].body)
        self.assertIn("Début : 26/10/2026 10:00", mail.outbox[0].body)
        self.assertIn("Lieu : C206", mail.outbox[0].body)
        self.assertIn("Fin : 26/10/2026 12:00", mail.outbox[0].body)
        notifications = Notification.objects.order_by("user__email")
        self.assertEqual(
            list(notifications.values_list("user__email", flat=True)),
            ["autre@example.com", "membre@example.com"],
        )
        self.assertTrue(
            all(
                notification.event == Notification.Event.DISTRIBUTION_OPENED
                and notification.channel == Notification.Channel.EMAIL
                and notification.sent_at is not None
                for notification in notifications
            )
        )

    def test_opening_does_not_email_the_distribution_closed_as_a_side_effect(self):
        previous = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 20, 10, 0),
            location="A101",
            is_active=True,
        )
        self.client.force_login(self.admin)

        self.client.post(reverse("distribution_open", args=[self.distribution.pk]))

        previous.refresh_from_db()
        self.assertFalse(previous.is_active)
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(
            all(message.subject == "Distribution ouverte" for message in mail.outbox)
        )
        self.assertNotIn("A101", mail.outbox[0].body)

    def test_opening_an_open_distribution_does_not_send_again(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("distribution_open", args=[self.distribution.pk]))
        mail.outbox.clear()
        Notification.objects.all().delete()

        self.client.post(reverse("distribution_open", args=[self.distribution.pk]))

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_closing_emails_active_members(self):
        self.distribution.is_active = True
        self.distribution.save(update_fields=["is_active"])
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("distribution_close", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("distributions"))
        self.assertContains(response, "La distribution est fermée.")
        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            ["autre@example.com", "membre@example.com"],
        )
        self.assertTrue(
            all(message.subject == "Distribution fermée" for message in mail.outbox)
        )
        self.assertIn("Il n'est plus possible de commander", mail.outbox[0].body)
        self.assertIn("Début : 26/10/2026 10:00", mail.outbox[0].body)
        self.assertIn("Lieu : C206", mail.outbox[0].body)
        self.assertIn("Fin : 26/10/2026 12:00", mail.outbox[0].body)
        notifications = Notification.objects.all()
        self.assertEqual(notifications.count(), 2)
        self.assertTrue(
            all(
                notification.event == Notification.Event.DISTRIBUTION_CLOSED
                and notification.channel == Notification.Channel.EMAIL
                and notification.sent_at is not None
                for notification in notifications
            )
        )

    def test_closing_a_closed_distribution_does_not_send(self):
        self.client.force_login(self.admin)

        self.client.post(reverse("distribution_close", args=[self.distribution.pk]))

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_opening_without_an_end_omits_the_end(self):
        self.distribution.ends_at = None
        self.distribution.location = ""
        self.distribution.save(update_fields=["ends_at", "location"])
        self.client.force_login(self.admin)

        self.client.post(reverse("distribution_open", args=[self.distribution.pk]))

        self.assertNotIn("Fin :", mail.outbox[0].body)
        self.assertIn("Lieu : non précisé", mail.outbox[0].body)

    def test_member_cannot_open_or_close(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse("distribution_open", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(len(mail.outbox), 0)
        self.distribution.refresh_from_db()
        self.assertFalse(self.distribution.is_active)

        self.distribution.is_active = True
        self.distribution.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("distribution_close", args=[self.distribution.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(len(mail.outbox), 0)
        self.distribution.refresh_from_db()
        self.assertTrue(self.distribution.is_active)

    def aware(self, year, month, day, hour, minute):
        return timezone.make_aware(
            datetime(year, month, day, hour, minute),
            timezone.get_current_timezone(),
        )
