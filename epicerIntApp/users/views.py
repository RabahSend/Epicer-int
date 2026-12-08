from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, UpdateView
from users.services import confirm_signup, send_signup_confirmation

from .forms import ProfileForm, SigninForm, SignupForm


class SignupPage(CreateView):
    template_name = "users/signup_form.html"
    form_class = SignupForm
    success_url = reverse_lazy("signup_done")

    def form_valid(self, form):
        response = super().form_valid(form)
        send_signup_confirmation(self.request, self.object)
        messages.info(
            self.request,
            f"Un e-mail de confirmation a été envoyé à {self.object.email}.",
        )
        return response


def signup_done(request):
    return render(request, "users/signup_done.html")


def confirm_signup_email(request, token):
    user = confirm_signup(token)
    if user is None:
        messages.error(request, "Ce lien de confirmation est invalide ou a expiré.")
        return redirect("signup")
    messages.success(
        request,
        "Votre adresse e-mail est confirmée. Vous pouvez vous connecter. "
        "La cotisation doit encore être validée par l'association.",
    )
    return redirect("login")


class SigninPage(LoginView):
    template_name = "users/login_form.html"
    form_class = SigninForm

    def get_default_redirect_url(self):
        if self.request.user.is_member:
            return reverse_lazy("products")
        return super().get_default_redirect_url()


class ProfilePage(LoginRequiredMixin, UpdateView):
    template_name = "users/profile.html"
    form_class = ProfileForm
    success_url = reverse_lazy("profile")

    def get_object(self, queryset=None):
        return self.request.user
