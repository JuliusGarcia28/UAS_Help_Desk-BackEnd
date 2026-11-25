from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncMonth
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_support.models import SupportSessionAI
from asset.models import Asset
from ticket.models import Ticket, STATUS_CHOICES
from user.models import User, Department
from user.permissions import IsAdmin

STATUS_LABELS = dict(STATUS_CHOICES)


class AdminReportView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]


class DashboardReportView(AdminReportView):

    def get(self, request):

        # Una sola consulta para todos los contadores de tickets
        tickets = Ticket.objects.aggregate(
            total_tickets=Count("id"),
            open_tickets=Count("id", filter=Q(status=1)),
            in_progress=Count("id", filter=Q(status=2)),
            resolved=Count("id", filter=Q(status=3)),
        )

        data = {
            **tickets,
            "total_assets": Asset.objects.count(),
            "total_users": User.objects.count(),
            "total_departments": Department.objects.count(),
            "ai_sessions": SupportSessionAI.objects.count(),
        }

        return Response(data)


class TicketsByStatusReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .values("status")
            .annotate(total=Count("id"))
            .order_by("status")
        )

        result = [
            {
                "status": STATUS_LABELS.get(item["status"], str(item["status"])),
                "total": item["total"],
            }
            for item in data
        ]

        return Response(result)


class TicketsByCategoryReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .values("category")
            .annotate(total=Count("id"))
            .order_by("-total")
        )

        return Response(list(data))


class TicketsByPriorityReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .values("priority")
            .annotate(total=Count("id"))
            .order_by("priority")
        )

        return Response(list(data))


class TicketsByTechnicianReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .filter(technician__isnull=False)
            .values(
                "technician",
                "technician__first_name",
                "technician__last_name"
            )
            .annotate(total=Count("id"))
            .order_by("-total")
        )

        return Response(list(data))


class TicketsByDepartmentReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .values("cliente__department__name")
            .annotate(total=Count("id"))
            .order_by("-total")
        )

        return Response(list(data))


class TicketsByMonthReport(AdminReportView):

    def get(self, request):

        data = (
            Ticket.objects
            .annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(total=Count("id"))
            .order_by("month")
        )

        return Response(list(data))


class AverageResolutionTimeReport(AdminReportView):

    def get(self, request):

        avg = Ticket.objects.filter(
            status=3,
            resolution_time__isnull=False
        ).aggregate(avg=Avg("resolution_time"))

        return Response(avg)
