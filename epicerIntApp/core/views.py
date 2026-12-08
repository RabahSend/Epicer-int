from django.http import HttpResponse
from django.views.generic import TemplateView
from orders.models import Distribution


class HomePage(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_distribution"] = (
            Distribution.objects.filter(is_active=True).order_by("starts_at").first()
        )
        return context


def health(request):
    return HttpResponse("ok")
