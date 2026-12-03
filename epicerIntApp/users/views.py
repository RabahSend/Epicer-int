from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView
from django.urls import reverse_lazy
from django.views.generic import CreateView, UpdateView

from .forms import ProfileForm, SignupForm


class SignupPage(CreateView):
	template_name = "users/signup_form.html"
	form_class = SignupForm
	success_url = reverse_lazy("profile")

	def form_valid(self, form):
		response = super().form_valid(form)
		login(self.request, self.object, backend="django.contrib.auth.backends.ModelBackend")
		messages.info(
			self.request,
			"Votre compte est créé. La cotisation doit être validée par l'association avant de commander.",
		)
		return response


class SigninPage(LoginView):
	template_name = "users/login_form.html"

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
