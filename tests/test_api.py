"""REST API tests. They need the optional runtime dependencies (fastapi, httpx); without them the
whole module is skipped. NOTE: in the authoring environment these dependencies were NOT installable,
so this module has never been executed (see docs/TEST_REPORT.md)."""
import importlib.util
import unittest

# 0.4.0: starlette's TestClient (used by fastapi.testclient and by the test-only shim) needs httpx OR its successor httpx2.
HAVE_DEPS = all(importlib.util.find_spec(m) for m in ("fastapi", "pydantic")) and any(importlib.util.find_spec(m) for m in ("httpx", "httpx2"))

if HAVE_DEPS:
    from fastapi.testclient import TestClient
    from ahc_node.api.app import create_app

from .helpers import NodeTestCase


def auth(token, session=None):
    h = {"Authorization": f"Bearer {token}"}
    if session:
        h["X-AHC-Session"] = session
    return h


@unittest.skipUnless(HAVE_DEPS, "fastapi/httpx/pydantic are not installed")
class ApiTests(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.client = TestClient(create_app(self.settings, self.node), raise_server_exceptions=False)
        self.h = auth(self.owner_token, "api-session-owner")

    def make_ai_token(self, grants):
        r = self.client.post("/v1/admin/actors", json={"name": "bot", "actor_type": "AI"}, headers=self.h)
        self.assertEqual(r.status_code, 201)
        aid, token = r.json()["actor"]["id"], r.json()["token"]
        for res, act, sens in grants:
            rr = self.client.put(f"/v1/admin/actors/{aid}/grants", headers=self.h,
                                 json={"resource": res, "action": act, "max_sensitivity": sens})
            self.assertEqual(rr.status_code, 200, rr.text)
        return aid, token

    def test_health_is_public_everything_else_needs_a_token(self):
        self.assertEqual(self.client.get("/v1/health").status_code, 200)
        for path in ("/v1/whoami", "/v1/memories", "/v1/decisions", "/v1/audit", "/v1/export"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.get("/v1/memories", headers=auth("ahc_wrong")).status_code, 401)
        self.assertEqual(self.client.get("/v1/memories", headers={"Authorization": "Basic abc"}).status_code, 401)

    def test_unexpected_host_header_is_rejected(self):
        self.assertEqual(self.client.get("/v1/health", headers={"Host": "evil.example"}).status_code, 400)

    def test_responses_are_not_cacheable(self):
        self.assertEqual(self.client.get("/v1/health").headers["cache-control"], "no-store")

    def test_memory_lifecycle_with_optimistic_locking(self):
        r = self.client.post("/v1/memories", headers=self.h, json={"title": "t", "content": "hello", "category": "note"})
        self.assertEqual(r.status_code, 201)
        mid = r.json()["id"]
        r = self.client.patch(f"/v1/memories/{mid}", headers=self.h, json={"expected_version": 1, "content": "new"})
        self.assertEqual(r.json()["version"], 2)
        r = self.client.patch(f"/v1/memories/{mid}", headers=self.h, json={"expected_version": 1, "content": "stale"})
        self.assertEqual((r.status_code, r.json()["error"], r.json()["current_version"]), (409, "version_conflict", 2))
        self.assertEqual(len(self.client.get(f"/v1/memories/{mid}/versions", headers=self.h).json()), 2)
        self.assertEqual(self.client.post("/v1/search", headers=self.h, json={"q": "new"}).json()[0]["id"], mid)
        self.assertEqual(self.client.get("/v1/search", params={"q": "new"}, headers=self.h).status_code, 200)
        self.assertEqual(self.client.delete(f"/v1/memories/{mid}", params={"expected_version": 2}, headers=self.h).status_code, 200)
        self.assertEqual(self.client.get(f"/v1/memories/{mid}", headers=self.h).status_code, 404)

    def test_clients_cannot_set_server_controlled_fields(self):
        _, tok = self.make_ai_token([("memory", "write", 1), ("decision", "write", 1)])
        for body in ({"title": "t", "content": "c", "category": "note", "confirmation_status": "HUMAN_CONFIRMED"},
                     {"title": "t", "content": "c", "category": "note", "governance_class": "AUTONOMOUS_ALLOWED"}):
            self.assertEqual(self.client.post("/v1/memories", headers=auth(tok), json=body).status_code, 422)
        r = self.client.post("/v1/decisions", headers=auth(tok),
                             json={"title": "t", "rationale": "r", "category": "constitution", "requested_class": "AUTONOMOUS_ALLOWED"})
        self.assertEqual((r.status_code, r.json()["decision_class"]), (201, "CONSTITUTIONAL"))

    def test_ai_cannot_use_admin_or_confirm_and_denials_leak_nothing(self):
        aid, tok = self.make_ai_token([("memory", "read", 1), ("memory", "write", 1)])
        r = self.client.post("/v1/memories", headers=auth(tok), json={"title": "SECRETTITLE", "content": "c", "category": "note"})
        mid = r.json()["id"]
        r = self.client.post("/v1/admin/actors", headers=auth(tok), json={"name": "x", "actor_type": "HUMAN"})
        self.assertEqual((r.status_code, r.json()["error"]), (403, "forbidden"))
        self.assertNotIn("SECRETTITLE", r.text)
        self.assertEqual(self.client.post(f"/v1/memories/{mid}/confirm", headers=auth(tok), json={"expected_version": 1}).status_code, 403)
        r = self.client.put(f"/v1/admin/actors/{aid}/grants", headers=auth(tok), json={"resource": "admin", "action": "manage", "max_sensitivity": 3})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("SECRETTITLE", self.client.get("/v1/audit", headers=self.h).text)

    def test_clearance_masks_existence(self):
        mid = self.client.post("/v1/memories", headers=self.h, json={"title": "s", "content": "c", "category": "note", "sensitivity": 3}).json()["id"]
        _, tok = self.make_ai_token([("memory", "read", 1)])
        self.assertEqual(self.client.get(f"/v1/memories/{mid}", headers=auth(tok)).status_code, 404)
        self.assertEqual(self.client.get(f"/v1/memories/{'0' * 32}", headers=auth(tok)).status_code, 404)

    def test_decision_state_machine_over_http(self):
        d = self.client.post("/v1/decisions", headers=self.h, json={"title": "t", "rationale": "r", "category": "note"}).json()
        t = lambda v, to: self.client.post(f"/v1/decisions/{d['id']}/transition", headers=self.h, json={"expected_version": v, "to_status": to})
        self.assertEqual(t(1, "REJECTED").status_code, 200)
        r = t(2, "APPROVED")
        self.assertEqual((r.status_code, r.json()["error"]), (409, "invalid_transition"))

    def test_session_id_is_recorded_in_audit(self):
        self.client.post("/v1/memories", headers=auth(self.owner_token, "my-session-0001"), json={"title": "t", "content": "c", "category": "note"})
        items = self.client.get("/v1/audit", headers=self.h).json()["items"]
        self.assertEqual(items[-1]["session_id"], "my-session-0001")

    def test_export_and_backup_endpoints(self):
        self.client.post("/v1/memories", headers=self.h, json={"title": "t", "content": "c", "category": "note"})
        from ahc_node.services.export import verify_export_document
        self.assertTrue(verify_export_document(self.client.get("/v1/export", headers=self.h).json()))
        self.assertEqual(self.client.post("/v1/admin/backup", headers=self.h).status_code, 201)
        self.assertTrue(self.client.get("/v1/audit/verify", headers=self.h).json()["ok"])


if __name__ == "__main__":
    unittest.main()
