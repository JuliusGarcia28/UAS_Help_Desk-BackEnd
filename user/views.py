import logging

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .authentication import is_user_enabled
from .email_service import send_password_reset_email
from .models import AuditLog, User, Department
from .permissions import IsAdmin
from .serializers import (
    LoginSerializer,
    UserSerializer,
    DepartmentSerializer,
    ChangePasswordSerializer,
)
from .utils import token_generator

logger = logging.getLogger(__name__)


# =========================
# HELPERS
# =========================

def _set_refresh_cookie(response, refresh):
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=str(refresh),
        max_age=int(
            settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()
        ),
        httponly=settings.REFRESH_COOKIE_HTTPONLY,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
    )


def _delete_refresh_cookie(response):
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def _password_errors(password, user=None):
    """Devuelve la lista de errores de validación o None si es válida."""
    if not isinstance(password, str) or not password:
        return ["La contraseña es requerida"]

    try:
        validate_password(password, user=user)
    except DjangoValidationError as e:
        return list(e.messages)

    return None


def _bad_request(error):
    return Response(
        {"error": error},
        status=status.HTTP_400_BAD_REQUEST
    )


def _get_user_from_token(request):
    """Valida uid + token de los enlaces de activación / recuperación."""
    uid = request.data.get("uid")
    token = request.data.get("token")

    user = None

    if uid and token:
        try:
            user = User.objects.filter(id=uid).first()
        except DjangoValidationError:
            # uid no es un UUID válido
            user = None

    if not user:
        return None, _bad_request("Usuario inválido")

    if not token_generator.check_token(user, token):
        return None, _bad_request("Token inválido")

    return user, None


# =========================
# AUTH
# =========================

class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]

        refresh = RefreshToken.for_user(user)

        AuditLog.objects.create(
            user=user,
            action="login",
            description="Inicio de sesión"
        )

        response = Response({
            "user": UserSerializer(user).data,
            "access": str(refresh.access_token),
        })

        _set_refresh_cookie(response, refresh)

        return response


class RefreshTokenView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        refresh_token = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)

        if not refresh_token:
            return Response(
                {"error": "Sesión no válida"},
                status=status.HTTP_401_UNAUTHORIZED
            )

        try:
            refresh = RefreshToken(refresh_token)

            user_id = refresh.payload.get(
                settings.SIMPLE_JWT.get("USER_ID_CLAIM", "user_id")
            )
            user = User.objects.filter(id=user_id).first()

            if not is_user_enabled(user):
                raise TokenError("Usuario inactivo")

            access_token = refresh.access_token

            if settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS"):

                # Invalida el refresh token anterior antes de emitir uno nuevo
                if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION"):
                    try:
                        refresh.blacklist()
                    except AttributeError:
                        pass

                refresh.set_jti()
                refresh.set_exp()
                refresh.set_iat()

            response = Response({"access": str(access_token)})

            if settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS"):
                _set_refresh_cookie(response, refresh)

            return response

        except TokenError:

            response = Response(
                {"error": "Sesión expirada"},
                status=status.HTTP_401_UNAUTHORIZED
            )

            _delete_refresh_cookie(response)

            return response


class Logout(APIView):
    # Se identifica por la cookie del refresh token, así el logout
    # funciona aunque el access token ya haya expirado.
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        refresh_token = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)

        if refresh_token:
            try:
                RefreshToken(refresh_token).blacklist()
            except TokenError:
                pass

        response = Response({"message": "Logout exitoso"})

        _delete_refresh_cookie(response)

        return response


class RequestPasswordReset(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    # Misma respuesta exista o no el correo, para no revelar
    # qué correos están registrados.
    GENERIC_MESSAGE = "Si el correo existe, recibirás instrucciones"

    def post(self, request):

        email = request.data.get("email")

        if not isinstance(email, str) or not email.strip():
            return _bad_request("El correo es requerido")

        user = User.objects.filter(
            email__iexact=email.strip(),
            is_active=True,
        ).first()

        if user:

            token = token_generator.make_token(user)

            reset_url = (
                f"{settings.FRONTEND_URL}/reset-password"
                f"?uid={user.id}&token={token}"
            )

            try:
                send_password_reset_email(user=user, reset_url=reset_url)
            except Exception:
                logger.exception(
                    "Error enviando correo de recuperación a %s",
                    user.email
                )

        return Response({"message": self.GENERIC_MESSAGE})


class ActivateAccount(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    def post(self, request):

        user, error = _get_user_from_token(request)

        if error:
            return error

        password = request.data.get("password")

        errors = _password_errors(password, user)

        if errors:
            return _bad_request(errors)

        user.set_password(password)
        user.email_verified = True
        user.status = 1
        user.save(update_fields=["password", "email_verified", "status"])

        return Response({"message": "Cuenta activada correctamente"})


class ResetPassword(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    def post(self, request):

        user, error = _get_user_from_token(request)

        if error:
            return error

        password = request.data.get("password")

        errors = _password_errors(password, user)

        if errors:
            return _bad_request(errors)

        user.set_password(password)
        user.save(update_fields=["password"])

        return Response({"message": "Contraseña actualizada"})


class ChangePassword(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        current_password = serializer.validated_data["current_password"]
        new_password = serializer.validated_data["new_password"]

        user = request.user

        if not user.check_password(current_password):
            return _bad_request("La contraseña actual es incorrecta")

        errors = _password_errors(new_password, user)

        if errors:
            return _bad_request(errors)

        user.set_password(new_password)
        user.save(update_fields=["password"])

        return Response({"message": "Contraseña actualizada correctamente"})


class UserView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


# =========================
# CRUD (solo administradores)
# =========================

class UserViewSet(viewsets.ModelViewSet):
    queryset = (
        User.objects
        .select_related("department")
        .order_by("username")
    )
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    # Prohibe la eliminación de usuarios a través de la API
    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "La eliminación de usuarios no está permitida."
        )


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.order_by("name")
    serializer_class = DepartmentSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    # Prohibe la eliminación de departamentos a través de la API
    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "La eliminación de departamentos no está permitida."
        )
