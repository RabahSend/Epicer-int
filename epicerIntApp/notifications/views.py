from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .models import Notification


@login_required
def notifications_page(request):
    notifications = request.user.notifications.filter(
        channel=Notification.Channel.IN_APP,
    )
    return render(
        request,
        "notifications/notifications.html",
        {"notifications": notifications},
    )