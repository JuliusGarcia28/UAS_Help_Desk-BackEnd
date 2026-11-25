from django.core.cache import cache
from rest_framework.test import APITestCase

from user.models import User


class BaseAPITestCase(APITestCase):

    def setUp(self):
        cache.clear()  # reinicia los contadores de throttling

    @staticmethod
    def make_user(username, role="client", password="Sup3r-Secreta!", **extra):
        user = User(
            username=username,
            email=f"{username}@example.com",
            role=role,
            status=extra.pop("status", 1),
            email_verified=extra.pop("email_verified", True),
            **extra,
        )
        user.set_password(password)
        user.save()
        return user
