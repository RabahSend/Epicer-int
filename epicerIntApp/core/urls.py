from django.urls import path

from .views import HomePage, health

urlpatterns = [
    path("", HomePage.as_view(), name="home"),
    path("health/", health, name="health"),
]
