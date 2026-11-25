from rest_framework import serializers

from asset.models import Asset
from user.models import Department, User

from .models import (
    Ticket,
    TicketHistory
)


# =========================
# TICKET DEPARTMENT
# =========================

class TicketDepartmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = Department
        fields = [
            "id",
            "name"
        ]


# =========================
# USER SIMPLE SERIALIZER
# =========================

class TicketUserSerializer(serializers.ModelSerializer):

    department = TicketDepartmentSerializer(
        read_only=True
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
            "department"
        ]


# =========================
# TICKET
# =========================

# Campos que solo pueden modificar ciertos roles
STAFF_ONLY_FIELDS = {"status", "diagnosis", "resolution"}
ADMIN_ONLY_FIELDS = {"technician"}


class TicketSerializer(serializers.ModelSerializer):

    client = TicketUserSerializer(
        source="cliente",
        read_only=True
    )

    technician_data = TicketUserSerializer(
        source="technician",
        read_only=True
    )

    technician = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role__in=["technician", "admin"]),
        required=False,
        allow_null=True
    )

    asset = serializers.PrimaryKeyRelatedField(
        queryset=Asset.objects.all(),
        required=False,
        allow_null=True
    )

    class Meta:

        model = Ticket

        fields = [
            "id",
            "code",
            "description",
            "category",
            "diagnosis",
            "resolution",
            "priority",
            "status",
            "source",
            "asset",
            "cliente",
            "technician",
            "client",
            "technician_data",
            "created_at",
            "updated_at",
            "finished_at",
            "resolution_time"
        ]

        read_only_fields = [
            "code",
            "cliente",
            "source",
            "created_at",
            "updated_at",
            "finished_at",
            "resolution_time",
        ]

    def validate_priority(self, value):
        if not 1 <= value <= 4:
            raise serializers.ValidationError(
                "La prioridad debe estar entre 1 y 4."
            )
        return value

    def validate_description(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "La descripción es requerida."
            )
        return value

    def validate(self, attrs):

        request = self.context.get("request")

        if not request:
            return attrs

        user = request.user
        role = user.role

        # Solo se consideran los campos que realmente cambian, así un
        # cliente que reenvía el ticket completo (PUT) no es rechazado.
        changed = {
            field
            for field, value in attrs.items()
            if self.instance is None
            or getattr(self.instance, field) != value
        }

        # En la creación, status por defecto (Abierto) no cuenta como cambio
        if self.instance is None and attrs.get("status", 1) == 1:
            changed.discard("status")

        if self.instance is None and attrs.get("technician") is None:
            changed.discard("technician")

        if role != "admin":

            forbidden = changed & ADMIN_ONLY_FIELDS

            if role == "client":
                forbidden |= changed & STAFF_ONLY_FIELDS

            if forbidden:
                raise serializers.ValidationError({
                    field: "No tienes permiso para modificar este campo."
                    for field in sorted(forbidden)
                })

        # Un cliente solo puede asociar sus propios equipos
        asset = attrs.get("asset")

        if (
            role == "client"
            and "asset" in changed
            and asset is not None
            and asset.responsible_id != user.id
        ):
            raise serializers.ValidationError({
                "asset": "Equipo inválido."
            })

        return attrs


# =========================
# TICKET HISTORY
# =========================

class TicketHistorySerializer(serializers.ModelSerializer):

    class Meta:
        model = TicketHistory

        fields = "__all__"
