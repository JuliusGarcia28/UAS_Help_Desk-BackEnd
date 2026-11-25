import hmac

from rest_framework.permissions import BasePermission
from django.conf import settings


class HasAgentAPIKey(BasePermission):

    message = "Credenciales de agente inválidas."

    def has_permission(self, request, view):
        api_key = request.headers.get("X-Agent-Key")
        expected = settings.AGENT_API_KEY

        if not api_key or not expected:
            return False

        # Comparación en tiempo constante para evitar ataques de timing
        return hmac.compare_digest(
            api_key.encode(),
            expected.encode()
        )


class AssetRolePermission(BasePermission):
    """
    GET: admin, técnico y cliente (el cliente solo ve sus equipos).
    POST: solo admin.
    PUT/PATCH: admin y técnico.
    """

    message = "No tienes permiso para realizar esta acción sobre el inventario."

    ROLES_BY_METHOD = {
        "GET": {"admin", "technician", "client"},
        "HEAD": {"admin", "technician", "client"},
        "OPTIONS": {"admin", "technician", "client"},
        "POST": {"admin"},
        "PUT": {"admin", "technician"},
        "PATCH": {"admin", "technician"},
        "DELETE": {"admin"},
    }

    def has_permission(self, request, view):
        allowed = self.ROLES_BY_METHOD.get(request.method, set())
        return request.user.is_authenticated and request.user.role in allowed
