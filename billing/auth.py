"""Single-operator authentication for the billing app.

The app is used by one person, so instead of a multi-user table the login
checks the credentials stored in settings (`LOGIN_USERNAME` / `LOGIN_PASSWORD`
— both readable from `.env`, defaults `Kamesh` / `Javas1503`).

A real `auth.User` row is created on the first successful login so Django's
session machinery, the admin site and `request.user` all keep working normally.
"""
from django.conf import settings
from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.models import User


class SiteAuthBackend(BaseBackend):
    """Authenticates against the configured operator credentials."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        expected_user = (settings.APP_USERNAME or "").strip()
        if username.strip().casefold() != expected_user.casefold():
            return None
        if password != settings.APP_PASSWORD:
            return None
        user, _ = User.objects.get_or_create(
            username=expected_user,
            defaults={"is_staff": False, "is_superuser": False},
        )
        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
