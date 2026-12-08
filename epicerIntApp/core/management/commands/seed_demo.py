from datetime import timedelta
from pathlib import Path

from catalog.models import Category, Product
from django.core.files import File
from django.core.management.base import BaseCommand
from django.utils import timezone
from orders.models import Distribution
from users.models import User

SEED_IMAGES_DIR = Path(__file__).resolve().parent.parent.parent / "seed_images"

DEMO_MEMBER_EMAIL = "membre@epicerint.local"
DEMO_MEMBER_PASSWORD = "projetinfo1A"

CATEGORIES = (
    "Féculents",
    "Fruits et légumes",
    "Conserves",
    "Produits sucrés",
)

PRODUCTS = (
    {
        "name": "Riz",
        "category": "Féculents",
        "price": "2.50",
        "stock": 20,
        "image": "riz.jpg",
    },
    {
        "name": "Pâtes",
        "category": "Féculents",
        "price": "1.80",
        "stock": 15,
        "image": "pates.jpg",
    },
    {
        "name": "Pommes",
        "category": "Fruits et légumes",
        "price": "1.50",
        "stock": 30,
        "image": "pommes.jpg",
    },
    {
        "name": "Carottes",
        "category": "Fruits et légumes",
        "price": "1.20",
        "stock": 25,
        "image": "carottes.png",
    },
    {
        "name": "Tomates pelées",
        "category": "Conserves",
        "price": "1.10",
        "stock": 18,
        "image": "tomates.jpg",
    },
    {
        "name": "Thon",
        "category": "Conserves",
        "price": "2.00",
        "stock": 12,
        "image": "thon.jpg",
    },
    {
        "name": "Biscuits",
        "category": "Produits sucrés",
        "price": "1.40",
        "stock": 10,
        "image": "biscuits.jpg",
    },
    {
        "name": "Chocolat",
        "category": "Produits sucrés",
        "price": "2.30",
        "stock": 8,
        "image": "chocolats.jpg",
    },
)


class Command(BaseCommand):
    help = "Ajoute les catégories, produits, un cotisant et une distribution de démonstration."

    def handle(self, *args, **options):
        for name in CATEGORIES:
            _, created = Category.objects.get_or_create(name=name)
            if created:
                self.stdout.write(f"Catégorie créée : {name}")

        categories = {category.name: category for category in Category.objects.all()}
        for product_data in PRODUCTS:
            existing = Product.objects.filter(name=product_data["name"])
            if existing.exists():
                self.stdout.write(f"Produit {product_data['name']} déjà présent.")
                for product in existing:
                    assign_seed_image(product, product_data["image"])
                continue
            product = Product.objects.create(
                name=product_data["name"],
                category=categories[product_data["category"]],
                price=product_data["price"],
                stock=product_data["stock"],
                is_active=True,
            )
            assign_seed_image(product, product_data["image"])
            self.stdout.write(f"Produit créé : {product_data['name']}")

        if User.objects.filter(email=DEMO_MEMBER_EMAIL).exists():
            self.stdout.write(f"Cotisant {DEMO_MEMBER_EMAIL} déjà présent.")
        else:
            User.objects.create_user(
                email=DEMO_MEMBER_EMAIL,
                password=DEMO_MEMBER_PASSWORD,
                first_name="Cotisant",
                last_name="Démo",
                is_member=True,
            )
            self.stdout.write(f"Cotisant créé : {DEMO_MEMBER_EMAIL}")

        if Distribution.objects.filter(is_active=True).exists():
            self.stdout.write("Une distribution active existe déjà.")
            return

        starts_at = timezone.now() + timedelta(days=2)
        Distribution.objects.create(
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=2),
            location="Télécom SudParis",
            is_active=True,
        )
        self.stdout.write("Distribution de démonstration créée.")


def assign_seed_image(product, filename):
    if product.image:
        return
    path = SEED_IMAGES_DIR / filename
    with path.open("rb") as image_file:
        product.image.save(path.name, File(image_file), save=True)
