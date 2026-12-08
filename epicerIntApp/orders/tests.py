from datetime import datetime
from decimal import Decimal

from catalog.models import Category, Product
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from orders.models import Distribution, Order, OrderItem, Payment
from orders.services import (
    cancel_order,
    collect_order_payment,
    create_order_from_cart,
    fail_order_payment,
    mark_order_as_picked_up,
    mark_order_as_ready,
    refund_order_payment,
)
from users.models import User


class CartAccessTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.add_url = reverse("add_to_cart", args=[self.product.pk])

    def test_visitor_is_sent_to_signup_when_adding_product(self):
        response = self.client.post(self.add_url, {"quantity": 1})

        self.assertRedirects(response, reverse("signup"))
        self.assertNotIn("cart", self.client.session)

    def test_non_member_cannot_add_product(self):
        user = User.objects.create_user(
            email="visitor@example.com", password="secure-test-password"
        )
        self.client.force_login(user)

        response = self.client.post(self.add_url, {"quantity": 1})

        self.assertRedirects(response, reverse("profile"))
        self.assertNotIn("cart", self.client.session)

    def test_member_can_add_only_available_quantity(self):
        user = User.objects.create_user(
            email="member@example.com", password="secure-test-password", is_member=True
        )
        self.client.force_login(user)

        response = self.client.post(self.add_url, {"quantity": 2}, follow=True)

        self.assertRedirects(response, reverse("products"))
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})
        self.assertContains(response, f"{self.product.name} a été ajouté au panier.")
        self.assertContains(response, 'class="message message--toast"')

        response = self.client.post(self.add_url, {"quantity": 2})

        self.assertRedirects(response, reverse("products"))
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})


class PlaceOrderTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.user = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )
        self.distribution.is_active = True
        self.distribution.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["cart"] = {str(self.product.pk): 2}
        session.save()

    def make_order(self, status):
        return Order.objects.create(
            user=self.user,
            distribution=self.distribution,
            status=status,
        )

    def test_paid_order_is_marked_picked_up(self):
        order = self.make_order(Order.Status.PAID)

        self.assertTrue(mark_order_as_picked_up(order))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PICKED_UP)
        self.assertIsNotNone(order.picked_up_at)

    def test_ready_order_is_marked_picked_up(self):
        order = self.make_order(Order.Status.READY)

        self.assertTrue(mark_order_as_picked_up(order))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PICKED_UP)
        self.assertIsNotNone(order.picked_up_at)

    def test_pending_cancelled_and_picked_up_orders_are_refused(self):
        for status in (
            Order.Status.PENDING,
            Order.Status.CANCELLED,
            Order.Status.PICKED_UP,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)

                self.assertFalse(mark_order_as_picked_up(order))
                order.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertIsNone(order.picked_up_at)

    def test_member_places_order_from_cart(self):
        response = self.client.post(reverse("place_order"))

        self.assertRedirects(response, reverse("orders"))
        order = Order.objects.get()
        self.assertEqual(order.user, self.user)
        self.assertEqual(order.distribution, self.distribution)
        self.assertEqual(order.status, Order.Status.PENDING)
        item = order.items.get()
        self.assertEqual(item.product, self.product)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.unit_price, Decimal("1.50"))
        self.assertEqual(self.client.session.get("cart", {}), {})
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)

    def test_member_cannot_place_order_without_active_distribution(self):
        self.distribution.is_active = False
        self.distribution.save()

        response = self.client.post(reverse("place_order"))

        self.assertRedirects(response, reverse("cart"))
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})

    def test_member_cannot_place_order_with_empty_cart(self):
        session = self.client.session
        session["cart"] = {}
        session.save()

        response = self.client.post(reverse("place_order"))

        self.assertRedirects(response, reverse("cart"))
        self.assertEqual(Order.objects.count(), 0)

    def test_cart_page_offers_order_validation(self):
        response = self.client.get(reverse("cart"))

        self.assertContains(response, "Valider la commande")

    def test_orders_page_shows_only_the_members_orders(self):
        self.client.post(reverse("place_order"))

        response = self.client.get(reverse("orders"))

        self.assertContains(response, "Pâtes x 2")
        self.assertContains(response, "En attente de paiement")

        other = User.objects.create_user(
            email="other@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.client.force_login(other)
        response = self.client.get(reverse("orders"))

        self.assertNotContains(response, "Pâtes")
        self.assertContains(response, "Vous n'avez pas encore de commande.")

    def test_member_cannot_place_order_when_stock_is_insufficient(self):
        session = self.client.session
        session["cart"] = {str(self.product.pk): 4}
        session.save()

        response = self.client.post(reverse("place_order"))

        self.assertRedirects(response, reverse("cart"), fetch_redirect_response=False)
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 4})

        response = self.client.get(reverse("cart"))

        self.assertContains(
            response, "La quantité demandée dépasse le stock disponible."
        )

    def test_ordering_the_whole_stock_keeps_the_product_visible_as_unavailable(self):
        session = self.client.session
        session["cart"] = {str(self.product.pk): 3}
        session.save()

        response = self.client.post(reverse("place_order"))

        self.assertRedirects(response, reverse("orders"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)

        response = self.client.get(reverse("products"))

        self.assertContains(response, "Pâtes")
        self.assertContains(response, "Indisponible")
        self.assertNotContains(response, "Ajouter au panier")


class DistributionManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="secure-test-password",
            is_staff=True,
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.distribution_data = {
            "starts_at": "2026-10-26T10:00",
            "ends_at": "2026-10-26T12:00",
            "location": "C206",
        }

    def test_visitor_is_sent_to_login(self):
        url = reverse("distributions")

        response = self.client.get(url)

        self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_member_cannot_manage_distributions(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse("distributions"), follow=True)

        self.assertRedirects(response, reverse("home"))
        self.assertContains(response, "Cette page est réservée aux administrateurs.")
        self.assertNotContains(response, reverse("distributions"))

    def test_admin_creates_a_closed_distribution(self):
        self.client.force_login(self.admin)
        already_open = Distribution.objects.create(
            starts_at=timezone.now(),
            location="A101",
            is_active=True,
        )

        response = self.client.post(
            reverse("distribution_create"), self.distribution_data
        )

        self.assertRedirects(response, reverse("distributions"))
        created = Distribution.objects.exclude(pk=already_open.pk).get()
        self.assertEqual(created.location, "C206")
        self.assertEqual(created.starts_at, self.aware(2026, 10, 26, 10, 0))
        self.assertEqual(created.ends_at, self.aware(2026, 10, 26, 12, 0))
        self.assertFalse(created.is_active)
        already_open.refresh_from_db()
        self.assertTrue(already_open.is_active)

    def test_admin_rejects_an_end_before_the_start(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("distribution_create"),
            {
                "starts_at": "2026-10-26T12:00",
                "ends_at": "2026-10-26T10:00",
                "location": "C206",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "La fin de la distribution ne peut pas être antérieure au début."
        )
        self.assertEqual(Distribution.objects.count(), 0)

    def test_admin_can_create_a_distribution_without_an_end(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("distribution_create"),
            {"starts_at": "2026-10-26T10:00", "ends_at": "", "location": "C206"},
        )

        self.assertRedirects(response, reverse("distributions"))
        distribution = Distribution.objects.get()
        self.assertIsNone(distribution.ends_at)

    def test_admin_updates_a_distribution_without_changing_its_status(self):
        self.client.force_login(self.admin)
        distribution = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 26, 10, 0),
            ends_at=self.aware(2026, 10, 26, 12, 0),
            location="C206",
            is_active=True,
        )

        response = self.client.post(
            reverse("distribution_edit", args=[distribution.pk]),
            {
                "starts_at": "2026-10-27T09:00",
                "ends_at": "2026-10-27T11:00",
                "location": "C207",
            },
        )

        self.assertRedirects(response, reverse("distributions"))
        distribution.refresh_from_db()
        self.assertEqual(distribution.location, "C207")
        self.assertEqual(distribution.starts_at, self.aware(2026, 10, 27, 9, 0))
        self.assertEqual(distribution.ends_at, self.aware(2026, 10, 27, 11, 0))
        self.assertTrue(distribution.is_active)

    def test_opening_a_distribution_closes_the_previous_one(self):
        self.client.force_login(self.admin)
        previous = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 20, 10, 0),
            location="C206",
            is_active=True,
        )
        current = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 26, 10, 0),
            location="C207",
            is_active=False,
        )

        response = self.client.post(reverse("distribution_open", args=[current.pk]))

        self.assertRedirects(response, reverse("distributions"))
        previous.refresh_from_db()
        current.refresh_from_db()
        self.assertFalse(previous.is_active)
        self.assertTrue(current.is_active)

    def test_admin_closes_a_distribution(self):
        self.client.force_login(self.admin)
        distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
            is_active=True,
        )

        response = self.client.post(
            reverse("distribution_close", args=[distribution.pk])
        )

        self.assertRedirects(response, reverse("distributions"))
        distribution.refresh_from_db()
        self.assertFalse(distribution.is_active)

    def test_new_orders_attach_to_the_opened_distribution(self):
        category = Category.objects.create(name="Féculents")
        product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        previous = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 20, 10, 0),
            location="C206",
            is_active=True,
        )
        current = Distribution.objects.create(
            starts_at=self.aware(2026, 10, 26, 10, 0),
            location="C207",
            is_active=False,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse("distribution_open", args=[current.pk]))

        order = create_order_from_cart(self.member, {str(product.pk): 1})

        self.assertEqual(order.distribution, current)
        previous.refresh_from_db()
        self.assertFalse(previous.is_active)

    def aware(self, year, month, day, hour, minute):
        return timezone.make_aware(
            datetime(year, month, day, hour, minute),
            timezone.get_current_timezone(),
        )


class DistributionOrdersTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="secure-test-password",
            is_staff=True,
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.picked_up_member = User.objects.create_user(
            email="picked-up@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.ready_member = User.objects.create_user(
            email="ready@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )
        self.other_distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C207",
        )
        self.pending = Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=Order.Status.PENDING,
        )
        self.ready = Order.objects.create(
            user=self.ready_member,
            distribution=self.distribution,
            status=Order.Status.READY,
        )
        self.picked_up_at = timezone.now()
        self.picked_up = Order.objects.create(
            user=self.picked_up_member,
            distribution=self.distribution,
            status=Order.Status.PICKED_UP,
            picked_up_at=self.picked_up_at,
        )
        Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=Order.Status.CANCELLED,
        )
        Order.objects.create(
            user=self.member,
            distribution=self.other_distribution,
            status=Order.Status.PAID,
        )
        self.orders_url = reverse("distribution_orders", args=[self.distribution.pk])

    def test_visitor_is_sent_to_login(self):
        response = self.client.get(self.orders_url)

        self.assertRedirects(response, f"{reverse('login')}?next={self.orders_url}")

    def test_member_cannot_consult_distribution_orders(self):
        self.client.force_login(self.member)

        response = self.client.get(self.orders_url, follow=True)

        self.assertRedirects(response, reverse("home"))
        self.assertContains(
            response, "Cette consultation est réservée aux administrateurs."
        )
        self.assertNotContains(response, reverse("distributions"))

    def test_admin_chooses_a_distribution(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("distributions"))

        self.assertContains(response, "C206")
        self.assertContains(response, self.orders_url)
        self.assertContains(response, reverse("distributions"))

    def test_admin_sees_not_picked_up_orders_by_default(self):
        self.client.force_login(self.admin)
        self.pending.refresh_from_db()

        response = self.client.get(self.orders_url)

        self.assertContains(response, "member@example.com")
        self.assertContains(response, "En attente de paiement")
        self.assertContains(response, "ready@example.com")
        self.assertContains(response, "Prête à récupérer")
        self.assertContains(
            response,
            timezone.localtime(self.pending.created_at).strftime("%d/%m/%Y %H:%M"),
        )
        self.assertNotContains(response, "picked-up@example.com")
        self.assertNotContains(response, "Annulée")
        self.assertNotContains(response, "Payée")

    def test_admin_filters_picked_up_orders(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.orders_url, {"filtre": "recuperees"})

        self.assertContains(response, "picked-up@example.com")
        self.assertContains(response, "Récupérée")
        self.assertContains(
            response,
            timezone.localtime(self.picked_up.picked_up_at).strftime("%d/%m/%Y %H:%M"),
        )
        self.assertNotContains(response, "member@example.com")
        self.assertNotContains(response, "ready@example.com")
        self.assertNotContains(response, "Annulée")
        self.assertNotContains(response, "Payée")
        self.assertNotContains(response, "En attente de paiement")


class MarkOrderReadyTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )

    def make_order(self, status):
        return Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=status,
        )

    def test_paid_order_becomes_ready(self):
        order = self.make_order(Order.Status.PAID)

        self.assertTrue(mark_order_as_ready(order))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)

    def test_other_statuses_are_refused(self):
        for status in (
            Order.Status.PENDING,
            Order.Status.READY,
            Order.Status.PICKED_UP,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)

                self.assertFalse(mark_order_as_ready(order))
                order.refresh_from_db()
                self.assertEqual(order.status, status)

    def test_admin_marks_a_paid_order_as_ready(self):
        order = self.make_order(Order.Status.PAID)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {"action": "mark_as_ready", "_selected_action": [order.pk]},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertContains(response, "est prête à récupérer")

    def test_member_cannot_open_the_order_admin(self):
        self.client.force_login(self.member)
        url = reverse("admin:orders_order_changelist")

        response = self.client.get(url)

        self.assertRedirects(response, f"/admin/login/?next={url}")


class CollectOrderPaymentTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )

    def make_order(self, status, quantity=2, unit_price="1.50"):
        order = Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=status,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
            unit_price=unit_price,
        )
        return order

    def test_admin_sees_products_on_the_order_list(self):
        self.make_order(Order.Status.PAID, quantity=2)
        self.client.force_login(self.admin)

        response = self.client.get(reverse("admin:orders_order_changelist"))

        self.assertContains(response, "Produits")
        self.assertContains(response, "Pâtes x 2")

    def test_pending_order_is_paid_and_payment_is_recorded(self):
        order = self.make_order(Order.Status.PENDING)

        self.assertTrue(
            collect_order_payment(order, provider="Lydia", external_id="tx-123")
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        payment = order.payment
        self.assertEqual(payment.amount, Decimal("3.00"))
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(payment.provider, "Lydia")
        self.assertEqual(payment.external_id, "tx-123")
        self.assertIsNotNone(payment.paid_at)

    def test_other_statuses_are_refused(self):
        for status in (
            Order.Status.PAID,
            Order.Status.READY,
            Order.Status.PICKED_UP,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)

                self.assertFalse(
                    collect_order_payment(order, provider="Lydia", external_id="tx-1")
                )
                order.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertFalse(Payment.objects.filter(order=order).exists())

    def test_stale_pending_order_is_not_paid_after_cancellation(self):
        order = self.make_order(Order.Status.PENDING)
        seen_before_cancel = Order.objects.get(pk=order.pk)
        self.assertTrue(cancel_order(order))
        self.product.refresh_from_db()
        stock_after_cancel = self.product.stock

        self.assertFalse(
            collect_order_payment(
                seen_before_cancel, provider="Lydia", external_id="tx-race"
            )
        )
        seen_before_cancel.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(seen_before_cancel.status, Order.Status.CANCELLED)
        self.assertFalse(Payment.objects.filter(order=order).exists())
        self.assertEqual(self.product.stock, stock_after_cancel)

    def test_failed_payment_is_updated(self):
        order = self.make_order(Order.Status.PENDING)
        payment = Payment.objects.create(
            order=order,
            amount=Decimal("0.00"),
            status=Payment.Status.FAILED,
        )

        self.assertTrue(
            collect_order_payment(order, provider="Lydia", external_id="tx-456")
        )
        order.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(Payment.objects.filter(order=order).count(), 1)
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(payment.amount, Decimal("3.00"))
        self.assertEqual(payment.provider, "Lydia")
        self.assertEqual(payment.external_id, "tx-456")
        self.assertIsNotNone(payment.paid_at)

    def test_admin_collects_a_pending_payment(self):
        order = self.make_order(Order.Status.PENDING)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "collect_payment",
                "apply": "1",
                "_selected_action": [order.pk],
                "provider": "Lydia",
                "external_id": "tx-789",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.provider, "Lydia")
        self.assertEqual(order.payment.external_id, "tx-789")
        self.assertContains(response, "est payée")

    def test_admin_cannot_collect_several_orders_at_once(self):
        first = self.make_order(Order.Status.PENDING)
        second = self.make_order(Order.Status.PENDING)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "collect_payment",
                "apply": "1",
                "_selected_action": [first.pk, second.pk],
                "provider": "Lydia",
                "external_id": "tx-shared",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sélectionne une seule commande")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Order.Status.PENDING)
        self.assertEqual(second.status, Order.Status.PENDING)
        self.assertFalse(Payment.objects.exists())

    def test_member_cannot_open_the_order_admin(self):
        self.client.force_login(self.member)
        url = reverse("admin:orders_order_changelist")

        response = self.client.get(url)

        self.assertRedirects(response, f"/admin/login/?next={url}")


class FailOrderPaymentTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )

    def make_order(self, status, quantity=2, unit_price="1.50"):
        order = Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=status,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
            unit_price=unit_price,
        )
        return order

    def test_pending_order_records_a_failed_payment(self):
        order = self.make_order(Order.Status.PENDING)
        stock = self.product.stock

        self.assertTrue(
            fail_order_payment(order, provider="Lydia", external_id="tx-123")
        )
        order.refresh_from_db()
        self.product.refresh_from_db()
        payment = order.payment
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(payment.amount, Decimal("3.00"))
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(payment.provider, "Lydia")
        self.assertEqual(payment.external_id, "tx-123")
        self.assertIsNone(payment.paid_at)
        self.assertEqual(self.product.stock, stock)

    def test_other_statuses_are_refused(self):
        stock = self.product.stock
        for status in (
            Order.Status.PAID,
            Order.Status.READY,
            Order.Status.PICKED_UP,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)

                self.assertFalse(
                    fail_order_payment(order, provider="Lydia", external_id="tx-1")
                )
                order.refresh_from_db()
                self.product.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertFalse(Payment.objects.filter(order=order).exists())
                self.assertEqual(self.product.stock, stock)

    def test_succeeded_or_refunded_payment_is_refused(self):
        for status in (Payment.Status.SUCCEEDED, Payment.Status.REFUNDED):
            with self.subTest(status=status):
                order = self.make_order(Order.Status.PENDING)
                payment = Payment.objects.create(
                    order=order,
                    amount=Decimal("3.00"),
                    status=status,
                    provider="Lydia",
                    external_id="tx-ok",
                )

                self.assertFalse(
                    fail_order_payment(order, provider="Carte", external_id="tx-ko")
                )
                order.refresh_from_db()
                payment.refresh_from_db()
                self.assertEqual(order.status, Order.Status.PENDING)
                self.assertEqual(payment.status, status)
                self.assertEqual(payment.provider, "Lydia")
                self.assertEqual(payment.external_id, "tx-ok")
                self.assertEqual(Payment.objects.filter(order=order).count(), 1)

    def test_existing_pending_payment_is_marked_failed(self):
        order = self.make_order(Order.Status.PENDING)
        payment = Payment.objects.create(
            order=order,
            amount=Decimal("0.00"),
            status=Payment.Status.PENDING,
        )

        self.assertTrue(
            fail_order_payment(order, provider="Lydia", external_id="tx-456")
        )
        order.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(Payment.objects.filter(order=order).count(), 1)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(payment.amount, Decimal("3.00"))
        self.assertEqual(payment.provider, "Lydia")
        self.assertEqual(payment.external_id, "tx-456")
        self.assertIsNone(payment.paid_at)

    def test_admin_records_a_failed_payment(self):
        order = self.make_order(Order.Status.PENDING)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "fail_payment",
                "apply": "1",
                "_selected_action": [order.pk],
                "provider": "Lydia",
                "external_id": "tx-789",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment.status, Payment.Status.FAILED)
        self.assertEqual(order.payment.provider, "Lydia")
        self.assertEqual(order.payment.external_id, "tx-789")
        self.assertContains(response, "est enregistré")

    def test_admin_cannot_fail_several_orders_at_once(self):
        first = self.make_order(Order.Status.PENDING)
        second = self.make_order(Order.Status.PENDING)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "fail_payment",
                "apply": "1",
                "_selected_action": [first.pk, second.pk],
                "provider": "Lydia",
                "external_id": "tx-shared",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sélectionne une seule commande")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Order.Status.PENDING)
        self.assertEqual(second.status, Order.Status.PENDING)
        self.assertFalse(Payment.objects.exists())

    def test_member_cannot_open_the_order_admin(self):
        self.client.force_login(self.member)
        url = reverse("admin:orders_order_changelist")

        response = self.client.get(url)

        self.assertRedirects(response, f"/admin/login/?next={url}")


class RefundOrderPaymentTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.other_product = Product.objects.create(
            name="Riz", category=category, price="2.00", stock=4
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="secure-test-password",
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )

    def make_order(self, status, quantity=2, payment_status=Payment.Status.SUCCEEDED):
        order = Order.objects.create(
            user=self.member,
            distribution=self.distribution,
            status=status,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
            unit_price="1.50",
        )
        if payment_status is not None:
            Payment.objects.create(
                order=order,
                amount=Decimal("3.00"),
                status=payment_status,
                provider="Lydia",
                external_id="tx-123",
            )
        return order

    def test_paid_ready_and_picked_up_orders_are_refunded_and_restocked(self):
        for status in (Order.Status.PAID, Order.Status.READY, Order.Status.PICKED_UP):
            with self.subTest(status=status):
                self.product.stock = 3
                self.product.save(update_fields=["stock"])
                order = self.make_order(status, quantity=2)

                self.assertTrue(refund_order_payment(order))
                order.refresh_from_db()
                self.product.refresh_from_db()
                payment = order.payment
                self.assertEqual(order.status, Order.Status.CANCELLED)
                self.assertEqual(payment.status, Payment.Status.REFUNDED)
                self.assertEqual(payment.amount, Decimal("3.00"))
                self.assertEqual(payment.provider, "Lydia")
                self.assertEqual(payment.external_id, "tx-123")
                self.assertEqual(self.product.stock, 5)

    def test_each_line_returns_to_stock(self):
        order = self.make_order(Order.Status.PICKED_UP, quantity=2)
        OrderItem.objects.create(
            order=order,
            product=self.other_product,
            quantity=1,
            unit_price="2.00",
        )

        self.assertTrue(refund_order_payment(order))
        self.product.refresh_from_db()
        self.other_product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(self.other_product.stock, 5)

    def test_pending_failed_and_refunded_payments_are_refused(self):
        stock = self.product.stock
        for payment_status in (
            Payment.Status.PENDING,
            Payment.Status.FAILED,
            Payment.Status.REFUNDED,
        ):
            with self.subTest(payment_status=payment_status):
                order = self.make_order(
                    Order.Status.PAID, payment_status=payment_status
                )

                self.assertFalse(refund_order_payment(order))
                order.refresh_from_db()
                self.product.refresh_from_db()
                self.assertEqual(order.status, Order.Status.PAID)
                self.assertEqual(order.payment.status, payment_status)
                self.assertEqual(self.product.stock, stock)

    def test_order_without_payment_is_refused(self):
        order = self.make_order(Order.Status.PAID, payment_status=None)
        stock = self.product.stock

        self.assertFalse(refund_order_payment(order))
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertFalse(Payment.objects.filter(order=order).exists())
        self.assertEqual(self.product.stock, stock)

    def test_pending_and_cancelled_orders_are_refused(self):
        stock = self.product.stock
        for status in (Order.Status.PENDING, Order.Status.CANCELLED):
            with self.subTest(status=status):
                order = self.make_order(status)

                self.assertFalse(refund_order_payment(order))
                order.refresh_from_db()
                self.product.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
                self.assertEqual(self.product.stock, stock)

    def test_admin_confirms_before_the_refund_is_recorded(self):
        order = self.make_order(Order.Status.PAID)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {"action": "refund_payment", "_selected_action": [order.pk]},
        )

        self.assertContains(response, "Rembourser")
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.product.stock, 3)

    def test_admin_refunds_a_succeeded_payment(self):
        order = self.make_order(Order.Status.READY)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "refund_payment",
                "apply": "1",
                "_selected_action": [order.pk],
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.REFUNDED)
        self.assertEqual(self.product.stock, 5)
        self.assertContains(response, "est remboursé")

    def test_admin_cannot_refund_a_failed_payment(self):
        order = self.make_order(Order.Status.PAID, payment_status=Payment.Status.FAILED)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "refund_payment",
                "apply": "1",
                "_selected_action": [order.pk],
            },
            follow=True,
        )

        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.FAILED)
        self.assertEqual(self.product.stock, 3)
        self.assertContains(response, "ne peut pas être remboursé")

    def test_admin_cannot_refund_several_orders_at_once(self):
        first = self.make_order(Order.Status.PAID)
        second = self.make_order(Order.Status.READY)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {
                "action": "refund_payment",
                "apply": "1",
                "_selected_action": [first.pk, second.pk],
            },
            follow=True,
        )

        self.assertContains(response, "Sélectionne une seule commande")
        first.refresh_from_db()
        second.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(first.status, Order.Status.PAID)
        self.assertEqual(second.status, Order.Status.READY)
        self.assertEqual(first.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(second.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.product.stock, 3)

    def test_member_cannot_open_the_order_admin(self):
        self.client.force_login(self.member)
        url = reverse("admin:orders_order_changelist")

        response = self.client.get(url)

        self.assertRedirects(response, f"/admin/login/?next={url}")


class CancelOrderTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Féculents")
        self.product = Product.objects.create(
            name="Pâtes", category=category, price="1.50", stock=3
        )
        self.other_product = Product.objects.create(
            name="Riz", category=category, price="2.00", stock=4
        )
        self.member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.distribution = Distribution.objects.create(
            starts_at=timezone.now(),
            location="C206",
        )

    def make_order(self, status, user=None, quantity=2):
        order = Order.objects.create(
            user=user or self.member,
            distribution=self.distribution,
            status=status,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
            unit_price="1.50",
        )
        return order

    def test_pending_order_is_cancelled_and_each_line_returns_to_stock(self):
        order = self.make_order(Order.Status.PENDING, quantity=2)
        OrderItem.objects.create(
            order=order,
            product=self.other_product,
            quantity=1,
            unit_price="2.00",
        )

        self.assertTrue(cancel_order(order))
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.other_product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(self.other_product.stock, 5)

    def test_cancelling_twice_returns_stock_only_once(self):
        order = self.make_order(Order.Status.PENDING, quantity=2)

        self.assertTrue(cancel_order(order))
        order.refresh_from_db()
        self.assertFalse(cancel_order(order))
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(self.product.stock, 5)

    def test_other_statuses_are_refused(self):
        for status in (
            Order.Status.PAID,
            Order.Status.READY,
            Order.Status.PICKED_UP,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)
                stock = self.product.stock

                self.assertFalse(cancel_order(order))
                order.refresh_from_db()
                self.product.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertEqual(self.product.stock, stock)

    def test_pending_order_with_a_failed_payment_can_be_cancelled(self):
        order = self.make_order(Order.Status.PENDING)
        payment = Payment.objects.create(
            order=order,
            amount=Decimal("3.00"),
            status=Payment.Status.FAILED,
        )

        self.assertTrue(cancel_order(order))
        order.refresh_from_db()
        payment.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(self.product.stock, 5)

    def test_orders_page_offers_cancellation_only_while_payment_is_pending(self):
        pending = self.make_order(Order.Status.PENDING)
        paid = self.make_order(Order.Status.PAID)
        self.client.force_login(self.member)

        response = self.client.get(reverse("orders"))

        self.assertContains(response, "Annuler la commande", count=1)
        self.assertContains(response, "<dialog", count=1)
        self.assertNotContains(response, "confirm(")
        self.assertContains(
            response,
            "Êtes-vous sûr de vouloir annuler cette commande ?",
            count=1,
        )
        self.assertContains(response, reverse("cancel_order", args=[pending.pk]))
        self.assertNotContains(response, reverse("cancel_order", args=[paid.pk]))

    def test_member_cancels_a_pending_order_from_the_orders_page(self):
        order = self.make_order(Order.Status.PENDING, quantity=2)
        self.client.force_login(self.member)

        response = self.client.post(
            reverse("cancel_order", args=[order.pk]), follow=True
        )

        self.assertRedirects(response, reverse("orders"))
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(self.product.stock, 5)
        self.assertContains(response, "Votre commande a été annulée.")
        self.assertContains(response, "Annulée")
        self.assertNotContains(response, "Annuler la commande")

    def test_member_cannot_cancel_an_order_that_is_no_longer_pending(self):
        self.client.force_login(self.member)
        for status in (
            Order.Status.PAID,
            Order.Status.READY,
            Order.Status.PICKED_UP,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                order = self.make_order(status)
                stock = self.product.stock

                response = self.client.post(
                    reverse("cancel_order", args=[order.pk]),
                    follow=True,
                )

                self.assertRedirects(response, reverse("orders"))
                order.refresh_from_db()
                self.product.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertEqual(self.product.stock, stock)
                self.assertContains(
                    response, "Cette commande ne peut plus être annulée."
                )

    def test_member_cannot_cancel_another_members_order(self):
        order = self.make_order(Order.Status.PENDING)
        stock = self.product.stock
        other = User.objects.create_user(
            email="other@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.client.force_login(other)

        response = self.client.post(reverse("cancel_order", args=[order.pk]))

        self.assertEqual(response.status_code, 404)
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(self.product.stock, stock)

    def test_visitor_is_sent_to_login(self):
        order = self.make_order(Order.Status.PENDING)
        url = reverse("cancel_order", args=[order.pk])

        response = self.client.post(url)

        self.assertRedirects(response, f"{reverse('login')}?next={url}")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
