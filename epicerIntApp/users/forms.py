from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils.html import format_html, format_html_join

from .models import User


class SignupForm(UserCreationForm):
    first_name = forms.CharField(label="Prénom", max_length=150)
    last_name = forms.CharField(label="Nom", max_length=150)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        password_help = (
            "Votre mot de passe ne peut pas trop ressembler à vos autres informations personnelles.",
            "Votre mot de passe doit contenir au minimum 8 caractères.",
            "Votre mot de passe ne peut pas être un mot de passe couramment utilisé.",
            "Votre mot de passe ne peut pas être entièrement numérique.",
        )
        self.fields["password1"].help_text = format_html(
            "<ul>{}</ul>",
            format_html_join("", "<li>{}</li>", ((text,) for text in password_help)),
        )
        self.fields["password2"].help_text = (
            "Saisissez à nouveau le même mot de passe pour vérification."
        )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def save(self, commit=True):
        self.instance.username = self.cleaned_data["email"]
        self.instance.is_active = False
        return super().save(commit=commit)


class SigninForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        if not user.is_active:
            raise ValidationError(
                "Confirmez votre adresse e-mail avant de vous connecter.",
                code="inactive",
            )


class ProfileForm(forms.ModelForm):
    first_name = forms.CharField(label="Prénom", max_length=150)
    last_name = forms.CharField(label="Nom", max_length=150)

    class Meta:
        model = User
        fields = ("first_name", "last_name")
