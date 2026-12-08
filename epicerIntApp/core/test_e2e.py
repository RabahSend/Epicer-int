import os
import re
from contextlib import contextmanager
from unittest.mock import patch

# Playwright fait tourner une boucle asyncio. Django bloque alors l'ORM synchrone.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

from catalog.models import Category, Product
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core import mail
from django.test import tag
from django.urls import reverse
from django.utils import timezone
from notifications.models import Notification
from orders.models import Distribution, Order, OrderItem, Payment
from users.models import User


@tag("e2e")
class EndToEndTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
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
        mail.outbox.clear()
        self.page = self.browser.new_page()

    def tearDown(self):
        self.page.close()

    def goto(self, viewname, *args):
        self.page.goto(self.live_server_url + reverse(viewname, args=args))

    @contextmanager
    def fake_sumup(self, order, status, transaction_id=""):
        return_url = self.live_server_url + reverse(
            "order_payment_return", args=[order.pk]
        )

        def send_the_browser_back(route):
            if "/payer/" not in route.request.url:
                route.continue_()
                return
            response = route.fetch(max_redirects=0)
            headers = dict(response.headers)
            headers["location"] = return_url
            route.fulfill(status=302, headers=headers)

        self.page.route("**/*", send_the_browser_back)
        checkout = {
            "id": "checkout-1",
            "status": "PENDING",
            "hosted_checkout_url": "https://checkout.sumup.com/pay/checkout-1",
            "transaction_id": "",
        }
        result = {
            "id": "checkout-1",
            "status": status,
            "transaction_id": transaction_id,
        }
        with (
            patch("orders.views.sumup_is_configured", return_value=True),
            patch("orders.views.create_checkout", return_value=checkout),
            patch("orders.views.retrieve_checkout", return_value=result),
        ):
            yield

    @contextmanager
    def local_payment(self):
        with patch("orders.views.sumup_is_configured", return_value=False):
            yield

    def test_visitor_browses_home_and_catalog_without_cart(self):
        category = Category.objects.create(name="Féculents")
        Product.objects.create(name="Pâtes", category=category, price="1.50", stock=3)

        self.goto("home")
        nav = self.page.get_by_role("navigation", name="Navigation principale")
        self.expect(
            self.page.get_by_role(
                "heading", name="Une épicerie solidaire pour les étudiants"
            )
        ).to_be_visible()
        self.expect(nav.get_by_role("link", name="Produits")).to_be_visible()
        self.expect(nav.get_by_role("link", name="Connexion")).to_be_visible()
        self.expect(nav.get_by_role("link", name="Adhérer")).to_be_visible()
        self.expect(nav.get_by_role("link", name="Mon panier")).to_have_count(0)

        self.goto("products")
        self.expect(self.page.get_by_role("heading", name="Pâtes")).to_be_visible()
        self.expect(self.page.get_by_text("Disponible - 3 en stock")).to_be_visible()
        self.expect(
            self.page.get_by_role("link", name="Adhérer et créer un compte")
        ).to_be_visible()
        self.expect(
            self.page.get_by_role("button", name="Ajouter au panier")
        ).to_have_count(0)
        self.expect(nav.get_by_role("link", name="Mon panier")).to_have_count(0)

    def test_signup_creates_account_without_active_membership(self):
        self.goto("signup")
        self.page.locator("#id_first_name").fill("Ada")
        self.page.locator("#id_last_name").fill("Lovelace")
        self.page.locator("#id_email").fill("ada@example.com")
        self.page.locator("#id_password1").fill("secure-test-password")
        self.page.locator("#id_password2").fill("secure-test-password")
        self.page.get_by_role("button", name="Créer mon compte").click()

        self.expect(
            self.page.get_by_role("heading", name="Confirmez votre adresse")
        ).to_be_visible()
        self.expect(self.page.get_by_text("ada@example.com")).to_be_visible()
        user = User.objects.get(email="ada@example.com")
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_member)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ada@example.com"])
        self.assertEqual(mail.outbox[0].subject, "Confirmez votre compte Épicer'INT")
        link = re.search(r"https?://\S+", mail.outbox[0].body).group(0)

        self.page.goto(link)
        self.expect(
            self.page.get_by_text("Votre adresse e-mail est confirmée.")
        ).to_be_visible()
        user.refresh_from_db()
        self.assertTrue(user.is_active)

        self.page.locator("#id_username").fill("ada@example.com")
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.goto("profile")
        self.expect(self.page.get_by_role("heading", name="Mon compte")).to_be_visible()
        self.expect(self.page.get_by_text("En attente de validation")).to_be_visible()
        nav = self.page.get_by_role("navigation", name="Navigation principale")
        self.expect(nav.get_by_role("link", name="Mon panier")).to_have_count(0)

    def test_member_adds_product_within_stock_and_places_order(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        Distribution.objects.create(
            starts_at=timezone.now(), location="C206", is_active=True
        )

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("products")
        self.page.locator(f"#quantity-{product.pk}").fill("2")
        self.page.get_by_role("button", name="Ajouter au panier").click()
        self.expect(
            self.page.get_by_text("Pâtes a été ajouté au panier.")
        ).to_be_visible()

        nav = self.page.get_by_role("navigation", name="Navigation principale")
        nav.get_by_role("link", name="Mon panier").click()
        self.expect(self.page.get_by_role("heading", name="Mon panier")).to_be_visible()
        self.page.get_by_role("button", name="Valider la commande").click()

        self.expect(
            self.page.get_by_text("Votre commande a été enregistrée.")
        ).to_be_visible()
        self.expect(self.page.get_by_text("En attente de paiement")).to_be_visible()
        order = Order.objects.get()
        self.assertEqual(order.user, member)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.items.get().quantity, 2)
        product.refresh_from_db()
        self.assertEqual(product.stock, 1)

    def test_non_member_cannot_add_to_cart(self):
        category = Category.objects.create(name="Féculents")
        Product.objects.create(name="Pâtes", category=category, price="1.50", stock=3)
        visitor = User.objects.create_user(
            email="visiteur@example.com",
            password="secure-test-password",
        )

        self.goto("login")
        self.page.locator("#id_username").fill(visitor.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("products")
        self.expect(
            self.page.get_by_role("link", name="Cotiser pour commander")
        ).to_be_visible()
        self.expect(
            self.page.get_by_role("button", name="Ajouter au panier")
        ).to_have_count(0)
        nav = self.page.get_by_role("navigation", name="Navigation principale")
        self.expect(nav.get_by_role("link", name="Mon panier")).to_have_count(0)

        self.goto("cart")
        self.expect(self.page.get_by_role("heading", name="Mon compte")).to_be_visible()
        self.expect(
            self.page.get_by_text(
                "Le panier est réservé aux membres dont la cotisation est active."
            )
        ).to_be_visible()

    def test_admin_activates_membership_opens_distribution_and_lists_orders(self):
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
        )
        admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )

        self.goto("login")
        self.page.locator("#id_username").fill(admin.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("admin:users_user_change", member.pk)
        self.page.get_by_label("Cotisation active").check()
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("was changed successfully")).to_be_visible()
        member.refresh_from_db()
        self.assertTrue(member.is_member)

        self.goto("distribution_create")
        self.page.locator("#id_starts_at").fill("2026-12-01T10:00")
        self.page.locator("#id_ends_at").fill("2026-12-01T18:00")
        self.page.locator("#id_location").fill("TSP")
        self.page.get_by_role("button", name="Enregistrer").click()
        self.expect(
            self.page.get_by_text("La distribution a été créée.")
        ).to_be_visible()
        self.page.get_by_role("button", name="Ouvrir").click()
        self.expect(
            self.page.get_by_text("La distribution est ouverte.")
        ).to_be_visible()

        distribution = Distribution.objects.get(location="TSP")
        self.assertTrue(distribution.is_active)
        Order.objects.create(
            user=member, distribution=distribution, status=Order.Status.PENDING
        )
        self.page.locator("table").get_by_role("link", name="Commandes").click()
        self.expect(self.page.get_by_text("membre@example.com")).to_be_visible()
        self.expect(self.page.get_by_text("En attente de paiement")).to_be_visible()

    def test_fake_sumup_paid_marks_order_paid(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="TSP",
            is_active=True,
        )
        order = Order.objects.create(user=member, distribution=distribution)
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1,
            unit_price=product.price,
        )
        product.stock = 3
        product.save(update_fields=["stock"])

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("orders")
        with self.fake_sumup(order, "PAID", transaction_id="tx-1"):
            self.page.get_by_role("button", name="Payer").click()
            self.expect(
                self.page.get_by_text("Votre commande est payée.")
            ).to_be_visible()

        self.expect(
            self.page.locator("article p").filter(has_text="Payée -")
        ).to_be_visible()
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(order.payment.external_id, "tx-1")
        self.assertEqual(product.stock, 3)

    def test_fake_sumup_failed_keeps_order_pending_and_stock(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="TSP",
            is_active=True,
        )
        order = Order.objects.create(user=member, distribution=distribution)
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1,
            unit_price=product.price,
        )
        product.stock = 3
        product.save(update_fields=["stock"])

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("orders")
        with self.fake_sumup(order, "FAILED"):
            self.page.get_by_role("button", name="Payer").click()
            self.expect(
                self.page.get_by_text(
                    "Le paiement a échoué. La commande reste en attente."
                )
            ).to_be_visible()

        self.expect(
            self.page.locator("article p").filter(has_text="En attente de paiement -")
        ).to_be_visible()
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment.status, Payment.Status.FAILED)
        self.assertEqual(order.payment.external_id, "checkout-1")
        self.assertEqual(product.stock, 3)

    def test_local_payment_confirmed_marks_order_paid(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="TSP",
            is_active=True,
        )
        order = Order.objects.create(user=member, distribution=distribution)
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=2,
            unit_price=product.price,
        )
        product.stock = 2
        product.save(update_fields=["stock"])

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("orders")
        with self.local_payment():
            self.page.get_by_role("button", name="Payer").click()
            self.expect(
                self.page.get_by_role(
                    "heading", name=f"Paiement de la commande n°{order.pk}"
                )
            ).to_be_visible()
            self.expect(self.page.get_by_text("Total : 3.00 €")).to_be_visible()
            self.page.get_by_role("button", name="Confirmer le paiement").click()
            self.expect(
                self.page.get_by_text("Votre commande est payée.")
            ).to_be_visible()

        self.expect(
            self.page.locator("article p").filter(has_text="Payée -")
        ).to_be_visible()
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(order.payment.amount, product.price * 2)
        self.assertEqual(product.stock, 2)

    def test_local_payment_refused_keeps_order_pending_and_stock(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="TSP",
            is_active=True,
        )
        order = Order.objects.create(user=member, distribution=distribution)
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1,
            unit_price=product.price,
        )
        product.stock = 3
        product.save(update_fields=["stock"])

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("orders")
        with self.local_payment():
            self.page.get_by_role("button", name="Payer").click()
            self.expect(
                self.page.get_by_role(
                    "heading", name=f"Paiement de la commande n°{order.pk}"
                )
            ).to_be_visible()
            self.page.get_by_role("button", name="Refuser le paiement").click()
            self.expect(
                self.page.get_by_text(
                    "Le paiement a échoué. La commande reste en attente."
                )
            ).to_be_visible()

        self.expect(
            self.page.locator("article p").filter(has_text="En attente de paiement -")
        ).to_be_visible()
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment.status, Payment.Status.FAILED)
        self.assertEqual(product.stock, 3)

    def test_admin_refunds_a_picked_up_order_and_restocks(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        other = Product.objects.create(
            name="Riz", category=category, price="2.00", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(), location="TSP"
        )
        order = Order.objects.create(
            user=member,
            distribution=distribution,
            status=Order.Status.PICKED_UP,
        )
        OrderItem.objects.create(
            order=order, product=product, quantity=2, unit_price=product.price
        )
        OrderItem.objects.create(
            order=order, product=other, quantity=1, unit_price=other.price
        )
        Payment.objects.create(
            order=order,
            amount="5.00",
            status=Payment.Status.SUCCEEDED,
            provider="Lydia",
            external_id="tx-1",
        )

        self.goto("login")
        self.page.locator("#id_username").fill(admin.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("admin:orders_order_changelist")
        self.page.locator('input[name="_selected_action"]').check()
        self.page.locator('select[name="action"]').select_option("refund_payment")
        self.page.get_by_role("button", name="Run").first.click()
        self.page.get_by_role("button", name="Rembourser", exact=True).click()
        self.expect(
            self.page.get_by_text(
                f"Le paiement de la commande n°{order.pk} est remboursé."
            )
        ).to_be_visible()

        order.refresh_from_db()
        product.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.REFUNDED)
        self.assertEqual(order.payment.external_id, "tx-1")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [member.email])
        self.assertEqual(
            mail.outbox[0].subject, f"Paiement remboursé : commande n°{order.pk}"
        )
        self.assertIn("5.00 €", mail.outbox[0].body)
        refunded = Notification.objects.get()
        self.assertEqual(refunded.user, member)
        self.assertEqual(refunded.event, Notification.Event.PAYMENT_REFUNDED)
        self.assertEqual(refunded.channel, Notification.Channel.EMAIL)
        self.assertIsNotNone(refunded.sent_at)
        self.assertEqual(product.stock, 5)
        self.assertEqual(other.stock, 5)

        self.goto("products")
        self.expect(
            self.page.get_by_text("Disponible - 5 en stock").first
        ).to_be_visible()

    def test_admin_cannot_refund_a_failed_payment(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(), location="TSP"
        )
        order = Order.objects.create(
            user=member, distribution=distribution, status=Order.Status.PAID
        )
        OrderItem.objects.create(
            order=order, product=product, quantity=2, unit_price=product.price
        )
        Payment.objects.create(
            order=order,
            amount="3.00",
            status=Payment.Status.FAILED,
            provider="Lydia",
            external_id="tx-ko",
        )

        self.goto("login")
        self.page.locator("#id_username").fill(admin.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("admin:orders_order_changelist")
        self.page.locator('input[name="_selected_action"]').check()
        self.page.locator('select[name="action"]').select_option("refund_payment")
        self.page.get_by_role("button", name="Run").first.click()
        self.page.get_by_role("button", name="Rembourser", exact=True).click()
        self.expect(
            self.page.get_by_text("ne peut pas être remboursé.")
        ).to_be_visible()

        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.FAILED)
        self.assertEqual(product.stock, 3)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_member_confirms_cancellation_of_a_pending_order(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=4
        )
        member = User.objects.create_user(
            email="membre@example.com",
            password="secure-test-password",
            is_member=True,
        )
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="TSP",
            is_active=True,
        )
        order = Order.objects.create(user=member, distribution=distribution)
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1,
            unit_price=product.price,
        )
        product.stock = 3
        product.save(update_fields=["stock"])

        self.goto("login")
        self.page.locator("#id_username").fill(member.email)
        self.page.locator("#id_password").fill("secure-test-password")
        self.page.get_by_role("button", name="Se connecter").click()
        self.expect(self.page.get_by_role("button", name="Déconnexion")).to_be_visible()

        self.goto("orders")
        self.page.get_by_role("button", name="Annuler la commande").click()
        dialog = self.page.get_by_role("dialog")
        self.expect(
            dialog.get_by_text("Êtes-vous sûr de vouloir annuler cette commande ?")
        ).to_be_visible()
        dialog.get_by_role("button", name="Oui").click()

        self.expect(
            self.page.get_by_text("Votre commande a été annulée.")
        ).to_be_visible()
        self.expect(
            self.page.locator("article p").filter(has_text="Annulée -")
        ).to_be_visible()
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(product.stock, 4)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [member.email])
        self.assertEqual(mail.outbox[0].subject, f"Commande n°{order.pk} annulée")
        cancelled = Notification.objects.get()
        self.assertEqual(cancelled.user, member)
        self.assertEqual(cancelled.event, Notification.Event.ORDER_CANCELLED)
        self.assertEqual(cancelled.channel, Notification.Channel.EMAIL)
        self.assertIsNotNone(cancelled.sent_at)
