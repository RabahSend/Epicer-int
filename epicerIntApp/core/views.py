from django.http import HttpResponse
from django.views.generic import TemplateView


class HomePage(TemplateView):
    template_name = "core/home.html"


def health(request):
    return HttpResponse("ok")