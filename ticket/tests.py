from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from asset.models import Asset
from config.test_utils import BaseAPITestCase
from ticket.models import Ticket, TicketHistory


class TicketModelTests(BaseAPITestCase):

    def setUp(self):
        super().setUp()
        self.client_user = self.make_user("cli")

    def test_codes_are_sequential(self):
        t1 = Ticket.objects.create(description="a", cliente=self.client_user)
        t2 = Ticket.objects.create(description="b", cliente=self.client_user)
        self.assertEqual(t1.code, "TK-001")
        self.assertEqual(t2.code, "TK-002")
        self.assertEqual(Ticket.objects.get(pk=t2.pk).code, "TK-002")

    def test_code_continues_from_highest_existing(self):
        Ticket.objects.create(description="a", cliente=self.client_user, code="TK-1000")
        t = Ticket.objects.create(description="b", cliente=self.client_user)
        self.assertEqual(t.code, "TK-1001")

    def test_resolution_time_and_reopen(self):
        t = Ticket.objects.create(description="a", cliente=self.client_user)
        Ticket.objects.filter(pk=t.pk).update(created_at=timezone.now() - timedelta(hours=3))

        t = Ticket.objects.get(pk=t.pk)
        t.status = 3
        t.save()
        t.refresh_from_db()
        self.assertIsNotNone(t.finished_at)
        self.assertEqual(t.resolution_time, Decimal("3.00"))

        t.status = 1
        t.save()
        t.refresh_from_db()
        self.assertIsNone(t.finished_at)
        self.assertIsNone(t.resolution_time)

    def test_history_snapshot_on_status_change(self):
        t = Ticket.objects.create(description="a", cliente=self.client_user)
        t = Ticket.objects.get(pk=t.pk)
        t.description = "solo descripcion"
        t.save()
        self.assertEqual(TicketHistory.objects.count(), 0)

        t.status = 2
        t._changed_by = self.client_user
        t.save()
        h = TicketHistory.objects.get()
        self.assertEqual(h.status, 1)  # estado anterior
        self.assertEqual(h.changed_by_email, self.client_user.email)


class TicketAPITests(BaseAPITestCase):

    def setUp(self):
        super().setUp()
        self.admin = self.make_user("adm", role="admin")
        self.tech = self.make_user("tec", role="technician")
        self.cli = self.make_user("cli")
        self.other = self.make_user("otro")
        self.my_asset = Asset.objects.create(
            hostname="pc1", asset_type="Laptop", model="X", serial_number="S1", responsible=self.cli
        )
        self.other_asset = Asset.objects.create(
            hostname="pc2", asset_type="Laptop", model="X", serial_number="S2", responsible=self.other
        )

    def test_client_creates_ticket_without_sending_cliente(self):
        self.client.force_authenticate(self.cli)
        res = self.client.post("/tickets/", {"description": "No enciende", "asset": str(self.my_asset.id)})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["cliente"], self.cli.id)
        self.assertEqual(res.data["code"], "TK-001")

    def test_client_cannot_use_foreign_asset(self):
        self.client.force_authenticate(self.cli)
        res = self.client.post("/tickets/", {"description": "x", "asset": str(self.other_asset.id)})
        self.assertEqual(res.status_code, 400)

    def test_client_cannot_reassign_owner_or_close_ticket(self):
        t = Ticket.objects.create(description="a", cliente=self.cli)
        self.client.force_authenticate(self.cli)

        res = self.client.patch(f"/tickets/{t.id}/", {"cliente": str(self.other.id)})
        self.assertEqual(res.status_code, 200)
        t.refresh_from_db()
        self.assertEqual(t.cliente, self.cli)  # campo de solo lectura

        res = self.client.patch(f"/tickets/{t.id}/", {"status": 3})
        self.assertEqual(res.status_code, 400)
        res = self.client.patch(f"/tickets/{t.id}/", {"technician": str(self.tech.id)})
        self.assertEqual(res.status_code, 400)

    def test_client_put_with_unchanged_fields_is_allowed(self):
        t = Ticket.objects.create(description="a", cliente=self.cli)
        self.client.force_authenticate(self.cli)
        res = self.client.put(
            f"/tickets/{t.id}/",
            {"description": "nueva", "status": 1, "priority": 2, "category": "Other"},
        )
        self.assertEqual(res.status_code, 200, res.data)

    def test_admin_assigns_and_technician_resolves(self):
        t = Ticket.objects.create(description="a", cliente=self.cli)

        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/tickets/{t.id}/", {"technician": str(self.tech.id)})
        self.assertEqual(res.status_code, 200, res.data)

        self.client.force_authenticate(self.tech)
        res = self.client.patch(f"/tickets/{t.id}/", {"status": 3, "resolution": "Cable"})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIsNotNone(res.data["finished_at"])

        res = self.client.patch(f"/tickets/{t.id}/", {"technician": str(self.admin.id)})
        self.assertEqual(res.status_code, 400)

        history = self.client.get(f"/tickets/{t.id}/history/")
        self.assertEqual(len(history.data), 1)
        self.assertEqual(history.data[0]["changed_by_email"], self.tech.email)

    def test_cannot_assign_client_as_technician(self):
        t = Ticket.objects.create(description="a", cliente=self.cli)
        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/tickets/{t.id}/", {"technician": str(self.other.id)})
        self.assertEqual(res.status_code, 400)

    def test_visibility_by_role(self):
        Ticket.objects.create(description="a", cliente=self.cli, technician=self.tech)
        Ticket.objects.create(description="b", cliente=self.other)

        for user, expected in [(self.admin, 2), (self.cli, 1), (self.tech, 1)]:
            self.client.force_authenticate(user)
            self.assertEqual(len(self.client.get("/tickets/").data), expected)

    def test_priority_out_of_range(self):
        self.client.force_authenticate(self.cli)
        res = self.client.post("/tickets/", {"description": "x", "priority": 9})
        self.assertEqual(res.status_code, 400)
