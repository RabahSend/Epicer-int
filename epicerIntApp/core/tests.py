from datetime import datetime
from decimal import Decimal
from tempfile import TemporaryDirectory

from catalog.models import Category, Product
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from django.views.defaults import server_error
from orders.models import Distribution
from users.models import User

from .management.commands.seed_demo import DEMO_MEMBER_EMAIL, PRODUCTS


class HomePageTests(TestCase):
    def test_homepage_introduces_the_association_without_mentioning_price(self):
        response = self.client.get("/")

        self.assertContains(response, "Épicer’INT accompagne")
        self.assertContains(response, "fruits et légumes frais")
        self.assertContains(response, "Venez nous rencontrer")
        self.assertContains(response, "Découvrir les produits")
        self.assertContains(response, "/static/core/favicon/favicon.ico")
        self.assertNotContains(response, "2 €")

    def test_homepage_says_when_no_distribution_is_open(self):
        Distribution.objects.create(
            starts_at=timezone.make_aware(datetime(2026, 12, 10, 14, 30)),
            location="Ancienne salle",
            is_active=False,
        )

        response = self.client.get("/")

        self.assertContains(
            response, "Aucune distribution n’est ouverte pour le moment."
        )
        self.assertNotContains(response, "Ancienne salle")

    def test_homepage_shows_active_distribution_date_and_location(self):
        Distribution.objects.create(
            starts_at=timezone.make_aware(datetime(2026, 12, 10, 12, 0)),
            location="TSP",
            is_active=True,
        )

        response = self.client.get("/")

        self.assertContains(response, "10/12/2026 12:00")
        self.assertContains(response, "Lieu : TSP")
        self.assertNotContains(response, "Aucune distribution n’est ouverte")


class SeedDemoTests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media.name)
        self.media_override.enable()

    def tearDown(self):
        self.media_override.disable()
        self.media.cleanup()

    def test_seed_demo_creates_catalogue_member_and_distribution(self):
        call_command("seed_demo")

        self.assertEqual(Category.objects.count(), 4)
        self.assertEqual(Product.objects.count(), len(PRODUCTS))
        for product_data in PRODUCTS:
            product = Product.objects.get(name=product_data["name"])
            self.assertTrue(product.image.name.endswith(product_data["image"]))
        member = User.objects.get(email=DEMO_MEMBER_EMAIL)
        self.assertTrue(member.is_member)
        self.assertTrue(member.check_password("projetinfo1A"))
        self.assertEqual(Distribution.objects.filter(is_active=True).count(), 1)

    def test_seed_demo_is_idempotent(self):
        call_command("seed_demo")
        images = {
            product.name: product.image.name for product in Product.objects.all()
        }

        call_command("seed_demo")

        self.assertEqual(Product.objects.count(), len(PRODUCTS))
        self.assertEqual(
            {product.name: product.image.name for product in Product.objects.all()},
            images,
        )
        self.assertEqual(User.objects.filter(email=DEMO_MEMBER_EMAIL).count(), 1)
        self.assertEqual(Distribution.objects.filter(is_active=True).count(), 1)

    def test_seed_demo_skips_products_when_the_name_already_exists(self):
        category = Category.objects.create(name="Féculents")
        Product.objects.create(name="Riz", category=category, price="1.00", stock=1)
        Product.objects.create(name="Riz", category=category, price="3.00", stock=2)

        call_command("seed_demo")

        rice = Product.objects.filter(name="Riz")
        self.assertEqual(rice.count(), 2)
        self.assertEqual(
            set(rice.values_list("price", flat=True)),
            {Decimal("1.00"), Decimal("3.00")},
        )
        self.assertTrue(all(product.image for product in rice))


class NavigationTests(TestCase):
    def test_staff_navigation_only_shows_staff_links(self):
        staff = User.objects.create_user(
            email="staff@example.com",
            password="secure-test-password",
            is_staff=True,
            is_member=True,
        )
        self.client.force_login(staff)

        response = self.client.get("/")

        self.assertContains(response, "Accueil")
        self.assertContains(response, "Produits")
        self.assertContains(response, "Distributions")
        self.assertContains(response, "Administration")
        self.assertContains(response, "Déconnexion")
        self.assertNotContains(response, "Commandes")
        self.assertNotContains(response, "Notifications")
        self.assertNotContains(response, "Mon compte")
        self.assertNotContains(response, "Mon panier")
        self.assertNotContains(response, "Adhérer")

    def test_member_navigation_keeps_member_links(self):
        member = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            is_member=True,
        )
        self.client.force_login(member)

        response = self.client.get("/")

        self.assertContains(response, "Commandes")
        self.assertContains(response, "Notifications")
        self.assertContains(response, "Mon compte")
        self.assertContains(response, "Mon panier")

    def test_visitor_navigation_keeps_signup_link(self):
        response = self.client.get("/")

        self.assertContains(response, "Connexion")
        self.assertContains(response, "Adhérer")


class HealthTests(SimpleTestCase):
    def test_health_returns_ok(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")


class ErrorPageTests(TestCase):
    @override_settings(DEBUG=False)
    def test_not_found_page_links_back_to_home(self):
        response = self.client.get("/page-introuvable/")

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Cette page est introuvable", status_code=404)
        self.assertContains(response, 'href="/"', status_code=404)
        self.assertContains(
            response, "/static/core/favicon/favicon.ico", status_code=404
        )

    def test_server_error_page_links_back_to_home(self):
        request = RequestFactory().get("/")
        response = server_error(request)

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Une erreur est survenue", status_code=500)
        self.assertContains(response, 'href="/"', status_code=500)
        self.assertContains(
            response, "/static/core/favicon/favicon.ico", status_code=500
        )
