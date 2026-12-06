from django.urls import path

from .views import notifications_page, subscribe_push


urlpatterns = [
    path("", notifications_page, name="notifications"),
    path("push/subscribe/", subscribe_push, name="subscribe-push"),
]