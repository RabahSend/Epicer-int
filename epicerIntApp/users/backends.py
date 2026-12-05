from django.contrib.auth.backends import ModelBackend


class AllowInactiveModelBackend(ModelBackend):
    """Laisse le formulaire de connexion expliquer qu'il faut confirmer l'e-mail."""

    def user_can_authenticate(self, user):
        return True
