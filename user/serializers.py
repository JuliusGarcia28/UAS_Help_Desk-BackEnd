import logging

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .authentication import is_user_enabled
from .email_service import send_activation_email
from .models import AuditLog, User, Department
from .utils import token_generator

logger = logging.getLogger(__name__)


class DepartmentSerializer(serializers.ModelSerializer):
    parent = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.all(),
        required=False,
        allow_null=True
    )

    class Meta:
        model = Department
        fields = ["id", "name", "description", "status", "parent"]

    def validate_parent(self, value):

        if not self.instance or value is None:
            return value

        # Recorre la cadena de padres buscando un ciclo
        parent = value
        visited = set()

        while parent and parent.pk not in visited:

            if parent.pk == self.instance.pk:
                raise serializers.ValidationError(
                    "Dependencia circular detectada"
                    if parent is not value
                    else "Un departamento no puede depender de sí mismo"
                )

            visited.add(parent.pk)
            parent = parent.parent

        return value


class UserSerializer(serializers.ModelSerializer):
    # Mostrar Objeto completo
    department = DepartmentSerializer(read_only=True)

    department_id = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.all(),
        source='department',
        write_only=True,
        required=False,
        allow_null=True
    )

    class Meta:
        model = User

        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
            "status",
            "email_verified",
            "department",
            "department_id"
        ]

        extra_kwargs = {
            "username": {"required": True},
            "email": {"required": True}
        }

    def validate_email(self, value):

        value = value.strip().lower()

        qs = User.objects.filter(email__iexact=value)

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                "Ya existe un usuario con este correo"
            )

        return value

    def create(self, validated_data):

        validated_data.pop("password", None)

        request = self.context.get("request")

        with transaction.atomic():

            user = User(**validated_data)
            user.status = 0
            user.email_verified = False
            user.set_unusable_password()
            user.save()

            token = token_generator.make_token(user)

            activation_url = (
                f"{settings.FRONTEND_URL}/activate-account"
                f"?uid={user.id}&token={token}"
            )

            try:
                send_activation_email(
                    user=user,
                    activation_url=activation_url
                )
            except Exception:
                logger.exception(
                    "Error enviando correo de activación a %s",
                    user.email
                )
                # La transacción revierte la creación del usuario
                raise serializers.ValidationError(
                    "Error al enviar el correo de activación"
                )

            AuditLog.objects.create(
                user=request.user if request else user,
                action="create",
                description=f"Usuario creado: {user.email}"
            )

        return user

    def update(self, instance, validated_data):

        request = self.context.get("request")

        if (
            request
            and request.user.role != "admin"
            and "role" in validated_data
        ):
            validated_data.pop("role")

        return super().update(instance, validated_data)


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):

        email = data.get("email", "").strip().lower()
        password = data.get("password")

        user = User.objects.filter(email__iexact=email).first()

        if user:
            user = authenticate(
                username=user.username,
                password=password
            )

        if not user:
            raise serializers.ValidationError(
                "Credenciales inválidas"
            )

        if not user.email_verified:
            raise serializers.ValidationError(
                "Debes activar tu cuenta"
            )

        if user.status != 1:
            raise serializers.ValidationError(
                "Usuario inactivo"
            )

        data["user"] = user

        return data


class ActiveUserTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Serializer del endpoint /token: aplica las mismas reglas que el login
    (correo verificado y usuario activo).
    """

    def validate(self, attrs):
        data = super().validate(attrs)

        if not is_user_enabled(self.user):
            raise serializers.ValidationError(
                "Usuario inactivo"
            )

        return data


class RequestPasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)
