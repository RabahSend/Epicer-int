from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import (
    ProfilePage,
    SigninPage,
    SignupPage,
    confirm_signup_email,
    signup_done,
)

urlpatterns = [
    path("connexion/", SigninPage.as_view(), name="login"),
    path("inscription/confirmation/", signup_done, name="signup_done"),
    path(
        "inscription/confirmer/<str:token>/",
        confirm_signup_email,
        name="signup_confirm",
    ),
    path("inscription/", SignupPage.as_view(), name="signup"),
    path("deconnexion/", LogoutView.as_view(), name="logout"),
    path("profil/", ProfilePage.as_view(), name="profile"),
]
