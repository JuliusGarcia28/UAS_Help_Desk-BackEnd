from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Asset
from .permissions import HasAgentAPIKey, AssetRolePermission
from .serializers import AssetSerializer, AgentAssetSerializer


# ViewSet de CRUD Completo para assets
class AssetViewSet(viewsets.ModelViewSet):

    serializer_class = AssetSerializer
    permission_classes = [IsAuthenticated, AssetRolePermission]

    def get_queryset(self):

        queryset = (
            Asset.objects
            .select_related("responsible__department")
            .order_by("-created_at")
        )

        if self.request.user.role == "client":
            queryset = queryset.filter(responsible=self.request.user)

        return queryset

    # Prohibe la eliminación de assets a través de la API
    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "La eliminación de assets no está permitida."
        )

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):

        # get_object() aplica el filtro por rol: un cliente solo
        # puede consultar el historial de sus propios equipos.
        asset = self.get_object()

        history = asset.history.order_by("-snapshot_date").values(
            "hostname",
            "serial_number",
            "cpu",
            "ram",
            "ip_address",
            "status",
            "user_email",
            "department_name",
            "snapshot_date",
            "change_reason",
        )

        return Response(list(history))


# Endpoint para ver detalles de asset para agente
class AgentAssetDetail(APIView):

    authentication_classes = []
    permission_classes = [HasAgentAPIKey]

    def get(self, request, serial):

        asset = Asset.objects.filter(serial_number=serial).first()

        if not asset:
            return Response({"exists": False}, status=status.HTTP_200_OK)

        return Response(
            {
                "exists": True,
                "data": AgentAssetSerializer(asset).data
            },
            status=status.HTTP_200_OK
        )


# Endpoint para registrar asset desde agente
class AgentRegisterAsset(APIView):

    authentication_classes = []
    permission_classes = [HasAgentAPIKey]

    def post(self, request):

        serializer = AgentAssetSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(
                {"message": "Inventario registrado"},
                status=status.HTTP_201_CREATED
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# Endpoint para actualizar asset desde agente
class AgentUpdateAsset(APIView):

    authentication_classes = []
    permission_classes = [HasAgentAPIKey]

    def patch(self, request, serial):

        asset = Asset.objects.filter(serial_number=serial).first()

        if not asset:
            return Response(
                {"error": "Asset no encontrado"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = AgentAssetSerializer(asset, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(
                {"message": "Inventario actualizado"},
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # El README documenta PUT/PATCH para este endpoint
    put = patch
