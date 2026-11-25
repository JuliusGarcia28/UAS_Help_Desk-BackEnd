from unittest.mock import patch, MagicMock

from ai_support.models import SupportSessionAI
from ai_support.services import parse_ai_response, generate_ai_response
from asset.models import Asset
from config.test_utils import BaseAPITestCase
from ticket.models import Ticket

AI_DATA = {"response": "Reinicia", "priority": 3, "category": "Hardware", "diagnosis": "RAM"}


class ParseTests(BaseAPITestCase):

    def test_normalizes_values(self):
        data = parse_ai_response('```json\n{"response": "ok", "priority": 9, "category": "X"}\n```')
        self.assertEqual(data["priority"], 4)
        self.assertEqual(data["category"], "Other")
        self.assertEqual(data["diagnosis"], "Sin diagnóstico.")

    @patch("ai_support.services.get_client")
    def test_invalid_json_fallback(self, get_client):
        get_client.return_value.models.generate_content.return_value = MagicMock(text="no json")
        user = self.make_user("u")
        asset = Asset(hostname="h", asset_type="t", model="m", serial_number="s")
        self.assertEqual(generate_ai_response(user, asset, "x")["category"], "Other")


class ChatTests(BaseAPITestCase):

    def setUp(self):
        super().setUp()
        self.cli = self.make_user("cli")
        self.asset = Asset.objects.create(
            hostname="pc1", asset_type="Laptop", model="X", serial_number="S1", responsible=self.cli
        )
        self.client.force_authenticate(self.cli)

    @patch("ai_support.views.generate_ai_response", return_value=AI_DATA)
    def test_chat_creates_session_with_messages(self, _):
        res = self.client.post("/support-ai/chat/", {"message": "No prende", "asset_id": str(self.asset.id)})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(res.data["messages"]), 2)

    def test_chat_invalid_asset_id(self):
        res = self.client.post("/support-ai/chat/", {"message": "x", "asset_id": "no-uuid"})
        self.assertEqual(res.status_code, 400)

    def test_escalate_twice_creates_single_ticket(self):
        session = SupportSessionAI.objects.create(
            cliente=self.cli, asset=self.asset, problem_description="falla",
            ai_response="r", category="Hardware", detected_priority=3,
        )
        r1 = self.client.post(f"/support-ai/{session.id}/escalate/")
        r2 = self.client.post(f"/support-ai/{session.id}/escalate/")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data["code"], "TK-001")
        self.assertEqual(r2.data["ticket_id"], r1.data["ticket_id"])
        self.assertEqual(Ticket.objects.count(), 1)

    def test_solved(self):
        session = SupportSessionAI.objects.create(
            cliente=self.cli, problem_description="p", ai_response="r"
        )
        self.assertEqual(self.client.post(f"/support-ai/{session.id}/solved/").status_code, 200)
        session.refresh_from_db()
        self.assertEqual(session.status, "solved")
