from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed


def is_user_enabled(user):
    """Un usuario puede operar solo si está activo y verificó su correo."""
    return bool(
        user
        and user.is_active
        and user.email_verified
        and user.status == 1
    )


class ActiveUserJWTAuthentication(JWTAuthentication):
    """
    Igual que JWTAuthentication, pero rechaza tokens de usuarios
    desactivados (status != 1) o sin correo verificado, para que
    desactivar un usuario corte su acceso de inmediato.
    """

    def get_user(self, validated_token):
        user = super().get_user(validated_token)

        if not is_user_enabled(user):
            raise AuthenticationFailed(
                "Usuario inactivo",
                code="user_inactive"
            )

        return user
