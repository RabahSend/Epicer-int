from django.conf import settings
from django.core.mail import EmailMessage
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.urls import reverse
from users.models import User

SIGNUP_SALT = "users.signup-confirmation"
SIGNUP_MAX_AGE = 60 * 60 * 24 * 3


def confirmation_token(user):
    return TimestampSigner(salt=SIGNUP_SALT).sign(str(user.pk))


def send_signup_confirmation(request, user):
    link = request.build_absolute_uri(
        reverse("signup_confirm", args=[confirmation_token(user)])
    )
    EmailMessage(
        subject="Confirmez votre compte Épicer'INT",
        body=(
            "Bonjour,\n\n"
            "Confirmez votre adresse e-mail pour activer votre compte Épicer'INT :\n"
            f"{link}\n\n"
            "Ce lien expire dans 3 jours.\n"
            "La cotisation doit ensuite être validée par l'association avant de commander.\n"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    ).send(fail_silently=False)


def confirm_signup(token):
    try:
        user_id = TimestampSigner(salt=SIGNUP_SALT).unsign(
            token, max_age=SIGNUP_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return None
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return None
    if not user.is_active:
        user.is_active = True
        user.save(update_fields=["is_active"])
    return user
