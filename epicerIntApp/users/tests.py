import re

from django.core import mail
from django.core.signing import TimestampSigner
from django.test import TestCase
from django.urls import reverse
from users.services import SIGNUP_SALT

from .models import User


def confirmation_token_from_email(message):
    match = re.search(r"/inscription/confirmer/([^/\s]+)", message.body)
    if match is None:
        raise AssertionError(message.body)
    return match.group(1)


class SignupTests(TestCase):
    def test_signup_password_help_text_is_in_french(self):
        response = self.client.get(reverse("signup"))

        self.assertContains(
            response,
            "Votre mot de passe ne peut pas trop ressembler à vos autres informations personnelles.",
        )
        self.assertContains(
            response,
            "Votre mot de passe doit contenir au minimum 8 caractères.",
        )
        self.assertContains(
            response,
            "Votre mot de passe ne peut pas être un mot de passe couramment utilisé.",
        )
        self.assertContains(
            response,
            "Votre mot de passe ne peut pas être entièrement numérique.",
        )
        self.assertContains(
            response,
            "Saisissez à nouveau le même mot de passe pour vérification.",
        )

    def test_signup_form_uses_aligned_field_layout(self):
        response = self.client.get(reverse("signup"))

        self.assertContains(response, 'class="account-form"')

    def test_signup_creates_non_member_account(self):
        response = self.client.post(
            reverse("signup"),
            {
                "first_name": "Adel",
                "last_name": "Khaldoun",
                "email": "visitor@example.com",
                "password1": "secure-test-password",
                "password2": "secure-test-password",
            },
        )

        self.assertRedirects(response, reverse("signup_done"))
        self.assertNotIn("_auth_user_id", self.client.session)
        user = User.objects.get(email="visitor@example.com")
        self.assertEqual(user.first_name, "Adel")
        self.assertEqual(user.last_name, "Khaldoun")
        self.assertEqual(user.username, "visitor@example.com")
        self.assertFalse(user.is_member)
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["visitor@example.com"])
        token = confirmation_token_from_email(mail.outbox[0])
        self.assertEqual(TimestampSigner(salt=SIGNUP_SALT).unsign(token), str(user.pk))
        self.assertIn(reverse("signup_confirm", args=[token]), mail.outbox[0].body)

    def test_signup_allows_creating_multiple_accounts(self):
        for email in ("first@example.com", "second@example.com"):
            response = self.client.post(
                reverse("signup"),
                {
                    "first_name": "Test",
                    "last_name": "User",
                    "email": email,
                    "password1": "secure-test-password",
                    "password2": "secure-test-password",
                },
            )

            self.assertRedirects(response, reverse("signup_done"))

        self.assertEqual(User.objects.filter(is_active=False).count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_confirmation_link_activates_the_account(self):
        self.client.post(
            reverse("signup"),
            {
                "first_name": "Adel",
                "last_name": "Khaldoun",
                "email": "visitor@example.com",
                "password1": "secure-test-password",
                "password2": "secure-test-password",
            },
        )
        user = User.objects.get(email="visitor@example.com")
        token = confirmation_token_from_email(mail.outbox[0])

        response = self.client.get(
            reverse("signup_confirm", args=[token]),
            follow=True,
        )

        self.assertRedirects(response, reverse("login"))
        self.assertContains(response, "Votre adresse e-mail est confirmée.")
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_member)

    def test_invalid_confirmation_link_does_not_activate_the_account(self):
        self.client.post(
            reverse("signup"),
            {
                "first_name": "Adel",
                "last_name": "Khaldoun",
                "email": "visitor@example.com",
                "password1": "secure-test-password",
                "password2": "secure-test-password",
            },
        )

        response = self.client.get(
            reverse("signup_confirm", args=["lien-invalide"]), follow=True
        )

        self.assertRedirects(response, reverse("signup"))
        self.assertContains(
            response, "Ce lien de confirmation est invalide ou a expiré."
        )
        self.assertFalse(User.objects.get(email="visitor@example.com").is_active)

    def test_unconfirmed_account_cannot_log_in(self):
        self.client.post(
            reverse("signup"),
            {
                "first_name": "Adel",
                "last_name": "Khaldoun",
                "email": "visitor@example.com",
                "password1": "secure-test-password",
                "password2": "secure-test-password",
            },
        )

        response = self.client.post(
            reverse("login"),
            {"username": "visitor@example.com", "password": "secure-test-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "Confirmez votre adresse e-mail avant de vous connecter."
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_profile_requires_authentication(self):
        response = self.client.get(reverse("profile"))

        self.assertRedirects(response, f"{reverse('login')}?next={reverse('profile')}")


class LoginRedirectTests(TestCase):
    def setUp(self):
        self.password = "secure-test-password"
        self.member = User.objects.create_user(
            email="member@example.com",
            password=self.password,
            is_member=True,
        )
        self.non_member = User.objects.create_user(
            email="visitor@example.com",
            password=self.password,
        )

    def test_login_form_uses_aligned_field_layout(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, 'class="account-form"')

    def test_member_login_redirects_to_products(self):
        response = self.client.post(
            reverse("login"),
            {"username": self.member.email, "password": self.password},
        )

        self.assertRedirects(
            response,
            reverse("products"),
            fetch_redirect_response=False,
        )

    def test_non_member_login_keeps_home_redirect(self):
        response = self.client.post(
            reverse("login"),
            {"username": self.non_member.email, "password": self.password},
        )

        self.assertRedirects(
            response,
            reverse("home"),
            fetch_redirect_response=False,
        )


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="member@example.com",
            password="secure-test-password",
            first_name="Ancien",
            last_name="Nom",
        )
        self.client.force_login(self.user)

    def test_profile_form_uses_aligned_field_layout(self):
        response = self.client.get(reverse("profile"))

        self.assertContains(response, 'class="account-form"')

    def test_user_can_update_first_name_and_last_name(self):
        response = self.client.post(
            reverse("profile"),
            {
                "first_name": "Nouveau",
                "last_name": "Nom modifié",
            },
        )

        self.assertRedirects(response, reverse("profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Nouveau")
        self.assertEqual(self.user.last_name, "Nom modifié")

    def test_email_and_membership_cannot_be_updated_from_profile(self):
        response = self.client.post(
            reverse("profile"),
            {
                "first_name": "Nouveau",
                "last_name": "Nom",
                "email": "changed@example.com",
                "is_member": True,
            },
        )

        self.assertRedirects(response, reverse("profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "member@example.com")
        self.assertFalse(self.user.is_member)

    def test_profile_displays_account_information(self):
        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "member@example.com")
        self.assertContains(response, "En attente de validation")
        self.assertContains(response, f'href="{reverse("orders")}"')
