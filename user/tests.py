from unittest.mock import patch

from django.conf import settings
from rest_framework_simplejwt.tokens import RefreshToken

from config.test_utils import BaseAPITestCase
from user.models import User
from user.utils import token_generator

PASSWORD = "Sup3r-Secreta!"


class LoginTests(BaseAPITestCase):

    def test_login_returns_access_and_sets_cookie(self):
        self.make_user("ana")
        res = self.client.post("/auth/login/", {"email": "ANA@example.com", "password": PASSWORD})
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertIn(settings.REFRESH_COOKIE_NAME, res.cookies)

    def test_login_wrong_password(self):
        self.make_user("ana")
        res = self.client.post("/auth/login/", {"email": "ana@example.com", "password": "x"})
        self.assertEqual(res.status_code, 400)

    def test_inactive_user_cannot_login(self):
        self.make_user("ana", status=0)
        res = self.client.post("/auth/login/", {"email": "ana@example.com", "password": PASSWORD})
        self.assertEqual(res.status_code, 400)

    def test_token_endpoint_rejects_inactive_user(self):
        self.make_user("ana", status=0)
        res = self.client.post("/token", {"username": "ana", "password": PASSWORD})
        self.assertEqual(res.status_code, 400)

    def test_access_token_of_deactivated_user_is_rejected(self):
        user = self.make_user("ana")
        access = str(RefreshToken.for_user(user).access_token)
        User.objects.filter(pk=user.pk).update(status=0)
        res = self.client.get("/auth/user/", HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(res.status_code, 401)


class RefreshTests(BaseAPITestCase):

    def test_refresh_rotates_and_blacklists_old_token(self):
        user = self.make_user("ana")
        old = str(RefreshToken.for_user(user))

        self.client.cookies[settings.REFRESH_COOKIE_NAME] = old
        res = self.client.post("/auth/refresh/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertNotEqual(res.cookies[settings.REFRESH_COOKIE_NAME].value, old)

        # El token anterior ya no sirve
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = old
        res = self.client.post("/auth/refresh/")
        self.assertEqual(res.status_code, 401)

    def test_refresh_rejected_for_deactivated_user(self):
        user = self.make_user("ana")
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(RefreshToken.for_user(user))
        User.objects.filter(pk=user.pk).update(status=0)
        res = self.client.post("/auth/refresh/")
        self.assertEqual(res.status_code, 401)

    def test_logout_works_without_access_token(self):
        user = self.make_user("ana")
        refresh = str(RefreshToken.for_user(user))
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = refresh
        res = self.client.post("/auth/logout/")
        self.assertEqual(res.status_code, 200)

        self.client.cookies[settings.REFRESH_COOKIE_NAME] = refresh
        self.assertEqual(self.client.post("/auth/refresh/").status_code, 401)


class PasswordResetTests(BaseAPITestCase):

    @patch("user.views.send_password_reset_email")
    def test_same_message_whether_email_exists_or_not(self, send):
        self.make_user("ana")
        existing = self.client.post("/auth/request-password-reset/", {"email": "ana@example.com"})
        missing = self.client.post("/auth/request-password-reset/", {"email": "nadie@example.com"})
        self.assertEqual(existing.status_code, 200)
        self.assertEqual(existing.data, missing.data)
        send.assert_called_once()

    @patch("user.views.send_password_reset_email", side_effect=Exception("smtp caido"))
    def test_email_failure_does_not_500(self, send):
        self.make_user("ana")
        res = self.client.post("/auth/request-password-reset/", {"email": "ana@example.com"})
        self.assertEqual(res.status_code, 200)

    def test_reset_password_with_valid_token(self):
        user = self.make_user("ana")
        token = token_generator.make_token(user)
        res = self.client.post("/auth/reset-password/", {
            "uid": str(user.id), "token": token, "password": "Otra-Clave-2026"
        })
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Otra-Clave-2026"))

    def test_reset_password_invalid_uid_format(self):
        res = self.client.post("/auth/reset-password/", {
            "uid": "no-es-uuid", "token": "x", "password": "Otra-Clave-2026"
        })
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data, {"error": "Usuario inválido"})

    def test_activate_account(self):
        user = self.make_user("ana", status=0, email_verified=False)
        user.set_unusable_password()
        user.save()
        token = token_generator.make_token(user)
        res = self.client.post("/auth/activate-account/", {
            "uid": str(user.id), "token": token, "password": "Otra-Clave-2026"
        })
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.status, 1)
        self.assertTrue(user.email_verified)


class UserAdminTests(BaseAPITestCase):

    def test_non_admin_cannot_list_users(self):
        self.client.force_authenticate(self.make_user("ana"))
        self.assertEqual(self.client.get("/users/").status_code, 403)

    @patch("user.serializers.send_activation_email")
    def test_admin_creates_user_and_email_failure_rolls_back(self, send):
        self.client.force_authenticate(self.make_user("admin", role="admin"))

        res = self.client.post("/users/", {"username": "nuevo", "email": "nuevo@example.com", "role": "client"})
        self.assertEqual(res.status_code, 201)

        send.side_effect = Exception("fallo")
        res = self.client.post("/users/", {"username": "otro", "email": "otro@example.com", "role": "client"})
        self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(username="otro").exists())
