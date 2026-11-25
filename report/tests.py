from config.test_utils import BaseAPITestCase
from ticket.models import Ticket


class ReportTests(BaseAPITestCase):

    def test_dashboard_counts(self):
        admin = self.make_user("adm", role="admin")
        Ticket.objects.create(description="a", cliente=admin)
        Ticket.objects.create(description="b", cliente=admin, status=3)

        self.client.force_authenticate(admin)
        res = self.client.get("/reports/dashboard/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["total_tickets"], 2)
        self.assertEqual(res.data["open_tickets"], 1)
        self.assertEqual(res.data["resolved"], 1)

        res = self.client.get("/reports/tickets-status/")
        self.assertEqual({r["status"] for r in res.data}, {"Abierto", "Resuelto"})

    def test_reports_admin_only(self):
        self.client.force_authenticate(self.make_user("cli"))
        self.assertEqual(self.client.get("/reports/dashboard/").status_code, 403)
