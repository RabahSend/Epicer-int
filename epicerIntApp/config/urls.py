from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path(
        "service-worker.js",
        TemplateView.as_view(
            template_name="notifications/service-worker.js",
            content_type="application/javascript",
        ),
        name="service-worker",
    ),
    path('admin/', admin.site.urls),
    path('api/users/', include('users.urls')),
    path("", include("users.urls")),
    path("api/catalog/", include("catalog.urls")),
    path("api/orders/", include("orders.urls")),
    path("notifications/", include("notifications.urls")),
    path("orders/", include("orders.urls")),
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
