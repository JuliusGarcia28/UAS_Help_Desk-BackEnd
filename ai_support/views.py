from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import status
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from asset.models import Asset
from ticket.models import Ticket

from .models import (
    SupportSessionAI,
    SupportMessage
)
from .serializers import SupportSessionSerializer
from .services import generate_ai_response

MAX_MESSAGE_LENGTH = 4000


def _sessions_for(user):
    return (
        SupportSessionAI.objects
        .filter(cliente=user)
        .prefetch_related("messages")
        .order_by("-created_at")
    )


class AISupportChatView(APIView):

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai_chat"

    def post(self, request):

        problem = request.data.get("message")
        asset_id = request.data.get("asset_id")

        if not isinstance(problem, str):
            return Response(
                {"error": "El mensaje debe ser texto"},
                status=status.HTTP_400_BAD_REQUEST
            )

        problem = problem.strip()

        if not problem:
            return Response(
                {"error": "Mensaje requerido"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(problem) > MAX_MESSAGE_LENGTH:
            return Response(
                {"error": "El mensaje es demasiado largo"},
                status=status.HTTP_400_BAD_REQUEST
            )

        asset = None

        if asset_id:
            try:
                asset = Asset.objects.filter(
                    id=asset_id,
                    responsible=request.user
                ).first()
            except DjangoValidationError:
                # asset_id con formato inválido
                asset = None

        if not asset:
            return Response(
                {"error": "Equipo inválido"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # La llamada a la IA se hace fuera de la transacción para no
        # mantener una conexión/transacción abierta mientras responde.
        ai_data = generate_ai_response(request.user, asset, problem)

        with transaction.atomic():

            session = SupportSessionAI.objects.create(
                cliente=request.user,
                asset=asset,
                problem_description=problem,
                ai_response=ai_data["response"],
                detected_priority=ai_data["priority"],
                category=ai_data["category"],
                diagnosis=ai_data["diagnosis"]
            )

            SupportMessage.objects.bulk_create([
                SupportMessage(
                    session=session,
                    role="user",
                    content=problem
                ),
                SupportMessage(
                    session=session,
                    role="assistant",
                    content=ai_data["response"]
                ),
            ])

        session = _sessions_for(request.user).get(pk=session.pk)

        return Response(SupportSessionSerializer(session).data)


class AISupportSessionListView(ListAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = SupportSessionSerializer

    def get_queryset(self):
        return _sessions_for(self.request.user)


class AISupportSessionDetailView(RetrieveAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = SupportSessionSerializer
    lookup_field = "id"

    def get_queryset(self):
        return _sessions_for(self.request.user)


class AISupportEscalateView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):

        with transaction.atomic():

            # select_for_update evita crear dos tickets si el usuario
            # pulsa "escalar" dos veces seguidas.
            session = (
                SupportSessionAI.objects
                .select_for_update()
                .filter(id=session_id, cliente=request.user)
                .first()
            )

            if not session:
                return Response(
                    {"error": "Sesión no encontrada"},
                    status=status.HTTP_404_NOT_FOUND
                )

            if session.ticket_id:
                ticket = session.ticket

                return Response({
                    "message": "La sesión ya fue escalada",
                    "ticket_id": ticket.id,
                    "code": ticket.code
                })

            ticket = Ticket.objects.create(
                description=session.problem_description,
                category=session.category or "Other",
                diagnosis=session.diagnosis,
                priority=session.detected_priority,
                cliente=request.user,
                source="ai",
                asset=session.asset,
                status=1
            )

            session.ticket = ticket
            session.status = "escalated"
            session.save(update_fields=["ticket", "status"])

        return Response({
            "message": "Ticket generado",
            "ticket_id": ticket.id,
            "code": ticket.code
        })


class AISupportSolvedView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):

        updated = SupportSessionAI.objects.filter(
            id=session_id,
            cliente=request.user
        ).update(
            solved=True,
            status="solved"
        )

        if not updated:
            return Response(
                {"error": "Sesión no encontrada"},
                status=status.HTTP_404_NOT_FOUND
            )

        return Response({
            "message": "Sesión marcada como resuelta"
        })
