import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST
from push_notifications.models import WebPushDevice

from .models import Notification


@login_required
def notifications_page(request):
    notifications = request.user.notifications.filter(
        channel=Notification.Channel.IN_APP,
    )
    return render(
        request,
        "notifications/notifications.html",
        {
            "notifications": notifications,
            "webpush_public_key": settings.WEBPUSH_PUBLIC_KEY,
        },
    )


@login_required
@require_POST
def subscribe_push(request):
    try:
        data = json.loads(request.body)
        endpoint = data["endpoint"]
        p256dh = data["keys"]["p256dh"]
        auth = data["keys"]["auth"]
    except (json.JSONDecodeError, KeyError):
        return JsonResponse({"error": "Abonnement invalide."}, status=400)

    WebPushDevice.objects.update_or_create(
        registration_id=endpoint,
        defaults={
            "user": request.user,
            "p256dh": p256dh,
            "auth": auth,
            "browser": "CHROME",
            "active": True,
        },
    )

    return JsonResponse({"subscribed": True})


@login_required
@require_POST
def unsubscribe_push(request):
    try:
        endpoint = json.loads(request.body)["endpoint"]
    except (json.JSONDecodeError, KeyError):
        return JsonResponse({"error": "Abonnement invalide."}, status=400)

    WebPushDevice.objects.filter(
        user=request.user,
        registration_id=endpoint,
    ).delete()

    return JsonResponse({"subscribed": False})
