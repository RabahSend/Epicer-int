from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.views.defaults import server_error

from catalog.models import Category, Product
from orders.models import Distribution
from users.models import User

from .management.commands.seed_demo import DEMO_MEMBER_EMAIL, PRODUCTS


class SeedDemoTests(TestCase):
	def test_seed_demo_creates_catalogue_member_and_distribution(self):
		call_command("seed_demo")

		self.assertEqual(Category.objects.count(), 4)
		self.assertEqual(Product.objects.count(), len(PRODUCTS))
		member = User.objects.get(email=DEMO_MEMBER_EMAIL)
		self.assertTrue(member.is_member)
		self.assertTrue(member.check_password("projetinfo1A"))
		self.assertEqual(Distribution.objects.filter(is_active=True).count(), 1)

	def test_seed_demo_is_idempotent(self):
		call_command("seed_demo")
		call_command("seed_demo")

		self.assertEqual(Product.objects.count(), len(PRODUCTS))
		self.assertEqual(User.objects.filter(email=DEMO_MEMBER_EMAIL).count(), 1)
		self.assertEqual(Distribution.objects.filter(is_active=True).count(), 1)

	def test_seed_demo_skips_products_when_the_name_already_exists(self):
		category = Category.objects.create(name="Féculents")
		Product.objects.create(name="Riz", category=category, price="1.00", stock=1)
		Product.objects.create(name="Riz", category=category, price="3.00", stock=2)

		call_command("seed_demo")

		self.assertEqual(Product.objects.filter(name="Riz").count(), 2)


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

	def test_server_error_page_links_back_to_home(self):
		request = RequestFactory().get("/")
		response = server_error(request)

		self.assertEqual(response.status_code, 500)
		self.assertContains(response, "Une erreur est survenue", status_code=500)
		self.assertContains(response, 'href="/"', status_code=500)
