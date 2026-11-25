from django.test import override_settings

from asset.models import Asset, AssetHistory
from config.test_utils import BaseAPITestCase


class AssetTests(BaseAPITestCase):

    def setUp(self):
        super().setUp()
        self.admin = self.make_user("adm", role="admin")
        self.tech = self.make_user("tec", role="technician")
        self.cli = self.make_user("cli")
        self.other = self.make_user("otro")
        self.asset = Asset.objects.create(
            hostname="pc1", asset_type="Laptop", model="X", serial_number="S1", responsible=self.other
        )

    def test_client_cannot_see_history_of_foreign_asset(self):
        self.client.force_authenticate(self.cli)
        res = self.client.get(f"/inventory/{self.asset.id}/history/")
        self.assertEqual(res.status_code, 404)

    def test_history_is_recorded_on_change(self):
        self.client.force_authenticate(self.tech)
        res = self.client.patch(f"/inventory/{self.asset.id}/", {"ram": 16})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(AssetHistory.objects.count(), 1)

        res = self.client.get(f"/inventory/{self.asset.id}/history/")
        self.assertEqual(res.data[0]["user_email"], self.other.email)

    def test_role_permissions(self):
        self.client.force_authenticate(self.tech)
        data = {"hostname": "pc9", "asset_type": "PC", "model": "Y", "serial_number": "S9"}
        self.assertEqual(self.client.post("/inventory/", data).status_code, 403)

        self.client.force_authenticate(self.cli)
        self.assertEqual(self.client.patch(f"/inventory/{self.asset.id}/", {"ram": 8}).status_code, 403)

        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post("/inventory/", data).status_code, 201)
        self.assertEqual(self.client.delete(f"/inventory/{self.asset.id}/").status_code, 403)

    @override_settings(AGENT_API_KEY="clave-agente")
    def test_agent_key(self):
        self.assertEqual(self.client.get("/assets/agent/S1/").status_code, 403)
        res = self.client.get("/assets/agent/S1/", HTTP_X_AGENT_KEY="mala")
        self.assertEqual(res.status_code, 403)
        res = self.client.get("/assets/agent/S1/", HTTP_X_AGENT_KEY="clave-agente")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["exists"])

        res = self.client.put(
            "/assets/agent/update/S1/", {"ram": 32}, HTTP_X_AGENT_KEY="clave-agente"
        )
        self.assertEqual(res.status_code, 200)
