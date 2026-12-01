"""0.1.3 – Universal Human Interface: backend-side tests for the UI mount and for the API contract the UI relies on.

0.4.5: the UI tests run against the REAL api/app.py (create_app). Where fastapi is not installable, the test-only
FastAPI shim in tests/compat (see tests/conftest.py) provides the subset of the FastAPI API that app.py uses. The old
hand-written mirror of app.py (tests/harness/starlette_api.py) and its drift test were removed.
"""
from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path

from ahc_node import __version__
from ahc_node.ui import CSP, UI_DIR, asset_names

from .helpers import NodeTestCase

ROOT = Path(__file__).resolve().parents[1]
HAVE_STARLETTE = importlib.util.find_spec("starlette") is not None
if HAVE_STARLETTE:
    from starlette.testclient import TestClient as StarletteClient

    from ahc_node.api.app import create_app


class VersionAndPackaging(unittest.TestCase):
    def test_version_is_current_everywhere(self):
        self.assertEqual(__version__, "0.4.10")
        self.assertRegex((ROOT / "pyproject.toml").read_text(), r'(?m)^version = "0\.4\.10"')

    def test_ui_files_are_declared_as_package_data(self):
        py = (ROOT / "pyproject.toml").read_text()
        for pattern in ("ui/*", "ui/js/*.js", "ui/js/views/*.js", "ui/js/i18n/*.js"):
            self.assertIn(pattern, py)

    def test_expected_ui_assets_exist(self):
        names = set(asset_names())
        for n in ("index.html", "app.css", "sw.js", "manifest.webmanifest", "icon.svg", "js/main.js", "js/api.js",
                  "js/i18n/hu.js", "js/i18n/en.js", "js/views/admin.js"):
            self.assertIn(n, names)

    def test_migrations_untouched_by_ui_release(self):
        names = sorted(p.name for p in (ROOT / "src/ahc_node/migrations").glob("*.sql"))
        self.assertEqual(len(names), 14)  # 0001..0008 untouched (checksummed by the migrator), 0009 added in 0.4.5


class AppSourceWiring(unittest.TestCase):
    """The FastAPI app cannot run here, so its wiring is verified at source level."""
    src = (ROOT / "src/ahc_node/api/app.py").read_text()

    def test_ui_is_mounted_and_static_is_exempt_from_api_rate_budget_only(self):
        self.assertIn("mount_ui(app)", self.src)
        self.assertIn('request.url.path.startswith("/ui/")', self.src)
        self.assertIn("not is_static_ui and not bucket.take", self.src)

    def test_host_validation_still_precedes_everything(self):
        self.assertLess(self.src.index("valid_host(values"), self.src.index("is_static_ui"))

    def test_remote_still_disabled(self):
        self.assertIn('Remote API access is disabled', self.src)

    def test_endpoint_contract_is_exactly_the_documented_set(self):
        routes = set(re.findall(r'@app\.(get|post|put|patch|delete)\("([^"]+)"', self.src))
        base = {("get", "/v1/health"), ("get", "/v1/whoami"), ("post", "/v1/import/memories"), ("post", "/v1/memories/{memory_id}/purge"),
                ("post", "/v1/memories"), ("get", "/v1/memories"), ("get", "/v1/memories/{memory_id}"), ("patch", "/v1/memories/{memory_id}"),
                ("post", "/v1/memories/{memory_id}/confirm"), ("delete", "/v1/memories/{memory_id}"), ("get", "/v1/memories/{memory_id}/versions"),
                ("get", "/v1/search"), ("post", "/v1/search"), ("post", "/v1/decisions"), ("get", "/v1/decisions"), ("get", "/v1/decisions/{decision_id}"),
                ("patch", "/v1/decisions/{decision_id}"), ("post", "/v1/decisions/{decision_id}/transition"), ("get", "/v1/decisions/{decision_id}/versions"),
                ("get", "/v1/audit"), ("get", "/v1/audit/verify"), ("get", "/v1/export"), ("post", "/v1/admin/backup"), ("post", "/v1/admin/actors"),
                ("get", "/v1/admin/actors"), ("put", "/v1/admin/actors/{actor_id}/grants"), ("delete", "/v1/admin/actors/{actor_id}/grants/{resource}/{action}"),
                ("post", "/v1/admin/actors/{actor_id}/disable"), ("post", "/v1/admin/actors/{actor_id}/rotate-token"), ("post", "/v1/admin/actors/{actor_id}/revoke-tokens")}
        self.assertEqual(routes, base | {("get", "/v1/capabilities")} | {("post", "/v1/ai/chat"), ("post", "/v1/ai/proposals"), ("post", "/v1/ai/orchestrate")} | {('post', '/v1/devices/bundle-send'), ('post', '/v1/devices/retire-vault'), ('post', '/v1/devices/network-send'), ('post', '/v1/devices/rotate-vault'), ('post', '/v1/devices/identity'), ('post', '/v1/devices/pair'), ('post', '/v1/devices/revoke'), ('post', '/v1/devices/send'), ('post', '/v1/devices/receive'), ('get', '/v1/devices/inbox'), ('post', '/v1/devices/resolve'), ('post', '/v1/devices/rotate'), ('post', '/v1/devices/purge'), ('get', '/v1/devices/peers')} | {("get","/v1/dashboard"),("post","/v1/projects"),("get","/v1/projects"),("get","/v1/projects/{project_id}"),("patch","/v1/projects/{project_id}"),
        ("post","/v1/tasks"),("get","/v1/tasks"),("get","/v1/tasks/{task_id}"),("patch","/v1/tasks/{task_id}"),("post","/v1/tasks/{task_id}/transition"),
        ("post","/v1/tasks/{task_id}/confirm"),("post","/v1/tasks/{task_id}/dependencies"),("delete","/v1/tasks/{task_id}/dependencies/{other_id}"),
        ("get","/v1/tasks/{task_id}/history"),("post","/v1/links"),("get","/v1/links/{kind}/{record_id}"),("delete","/v1/links/{link_id}"),
        ("get","/v1/contradictions"),("get","/v1/decisions/{decision_id}/intelligence"),("post","/v1/decisions/{decision_id}/options"),
        ("post","/v1/decisions/{decision_id}/reviews"),("post","/v1/decisions/{decision_id}/reviews/{review_id}/acknowledge"),
        ("put","/v1/decisions/{decision_id}/followup"),("post","/v1/workflows/derive"),("post","/v1/workflows/decisions/{decision_id}/delegate-review"),
        ("post","/v1/workflows/suggest-tasks")})

    def test_no_cli_only_operation_is_exposed(self):
        for word in ("restore", "reset-owner", "encrypt", "decrypt", "verify-backup"):
            self.assertNotIn("/v1/" + word, self.src)


@unittest.skipUnless(HAVE_STARLETTE, "starlette not installed")
class UiServing(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.settings = type(self.settings)(data_dir=self.settings.data_dir, allowed_hosts=("localhost", "testserver"))
        self.client = StarletteClient(create_app(self.settings, self.node), base_url="http://localhost:8765")

    def test_index_and_headers(self):
        r = self.client.get("/ui/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["content-type"])
        self.assertEqual(r.headers["content-security-policy"], CSP)
        self.assertEqual(r.headers["x-frame-options"], "DENY")
        self.assertEqual(r.headers["referrer-policy"], "no-referrer")
        self.assertEqual(r.headers["x-content-type-options"], "nosniff")
        self.assertEqual(r.headers["cache-control"], "no-store")  # same as every API response in app.py

    def test_csp_is_strict(self):
        for must in ("default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'", "frame-ancestors 'none'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(must, CSP)
        self.assertNotIn("unsafe", CSP)
        self.assertNotIn("*", CSP)

    def test_every_asset_served_with_correct_type(self):
        for name in asset_names():
            r = self.client.get("/ui/" + name)
            self.assertEqual(r.status_code, 200, name)
            self.assertEqual(r.content, (UI_DIR / name).read_bytes())
        self.assertIn("javascript", self.client.get("/ui/js/main.js").headers["content-type"])
        self.assertIn("manifest+json", self.client.get("/ui/manifest.webmanifest").headers["content-type"])

    def test_traversal_and_unknown_paths_404(self):
        for p in ("/ui/../pyproject.toml", "/ui/%2e%2e/pyproject.toml", "/ui/..%2fui.py", "/ui/js/../../ui.py", "/ui/js/nope.js", "/ui/%5c..%5cui.py",
                  "/ui/js/", "/ui/__init__.py", "/ui/js/main.js%00.png", "/ui//etc/passwd"):
            r = self.client.get(p)
            self.assertIn(r.status_code, (404, 400), p)
            self.assertNotIn(b"mount_ui", r.content)

    def test_only_get_and_head(self):
        for m in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, m)("/ui/").status_code, 405)
        self.assertEqual(self.client.head("/ui/").status_code, 200)

    def test_root_redirects_to_ui(self):
        r = self.client.get("/", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (307, "/ui/"))

    def test_static_files_do_not_consume_api_rate_budget(self):
        for _ in range(150):
            self.assertEqual(self.client.get("/ui/app.css").status_code, 200)
        self.assertEqual(self.client.get("/v1/health").status_code, 200)

    def test_api_rate_limit_still_applies(self):
        codes = [self.client.get("/v1/health").status_code for _ in range(130)]
        self.assertIn(429, codes)

    def test_host_validation_applies_to_ui(self):
        r = self.client.get("/ui/", headers={"Host": "evil.example"})
        self.assertEqual(r.status_code, 400)

    def test_api_requires_token_even_with_ui(self):
        self.assertEqual(self.client.get("/v1/memories").status_code, 401)
        self.assertEqual(self.client.get("/v1/audit").status_code, 401)

    def test_html_has_no_inline_script_or_third_party(self):
        html = self.client.get("/ui/").text
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")
        self.assertNotRegex(html, r'(src|href)="https?:')

    def test_ui_login_flow_contract(self):
        h = {"Authorization": "Bearer " + self.owner_token}
        me = self.client.get("/v1/whoami", headers=h).json()
        self.assertEqual((me["actor_id"], me["actor_type"]), ("owner", "HUMAN"))
        self.assertTrue({"resource", "action", "max_sensitivity"} <= set(me["grants"][0]))
        bad = self.client.get("/v1/whoami", headers={"Authorization": "Bearer nope"})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()["error"], "authentication_failed")


class UiApiContract(NodeTestCase):
    """Service-layer behaviour the UI depends on (trash derivation, purge, confirm, provenance)."""

    def test_trash_can_be_derived_from_audit_and_purged(self):
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        d = self.node.memory.delete(self.owner, m["id"], expected_version=m["version"])
        entries = [e for e in self.node.audit.list(self.owner, after_seq=0, limit=100)["items"] if e["action"] == "memory.delete"]
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual((e["resource_type"], e["resource_id"], e["outcome"]), ("memory", m["id"], "SUCCESS"))
        self.assertIsInstance(e["detail"], dict)
        self.assertEqual(e["detail"]["version"], d["version"])
        versions = self.node.memory.versions(self.owner, m["id"])  # owner may read versions of a deleted memory (title for the UI)
        self.assertEqual(versions[-1]["version"], d["version"])
        self.assertEqual(versions[0]["title"], "t")
        self.node.lifecycle.purge(self.owner, m["id"], expected_version=d["version"], confirmation="PURGE:" + m["id"])
        self.assertTrue(any(x["action"] == "memory.purge" and x["resource_id"] == m["id"] for x in self.node.audit.list(self.owner, after_seq=0, limit=100)["items"]))

    def test_purge_requires_exact_confirmation(self):
        from ahc_node.errors import ValidationFailed
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        d = self.node.memory.delete(self.owner, m["id"], expected_version=m["version"])
        for bad in ("PURGE", "purge:" + m["id"], "PURGE:other", ""):
            with self.assertRaises(ValidationFailed):
                self.node.lifecycle.purge(self.owner, m["id"], expected_version=d["version"], confirmation=bad)

    def test_ai_memory_is_proposed_and_ai_cannot_confirm(self):
        from ahc_node.errors import Forbidden
        ai = self.make_ai()
        m = self.node.memory.create(ai, title="x", content="y", category="note")
        self.assertEqual((m["confirmation_status"], m["memory_type"]), ("AI_PROPOSED", "AI_INFERENCE"))
        with self.assertRaises(Forbidden):
            self.node.memory.confirm(ai, m["id"], expected_version=m["version"])
        ok = self.node.memory.confirm(self.owner, m["id"], expected_version=m["version"])
        self.assertEqual(ok["confirmation_status"], "HUMAN_CONFIRMED")

    def test_governance_levels_exposed_for_ui(self):
        d = self.node.decisions.create(self.owner, title="t", rationale="r", category="constitution", requested_class="CONSTITUTIONAL")
        self.assertEqual((d["governance_level"], d["constitutional"]), ("HUMAN_APPROVAL_REQUIRED", True))
        d2 = self.node.decisions.create(self.owner, title="t", rationale="r", category="technical-delegated")
        self.assertEqual(d2["governance_level"], "DELEGATED_DOCUMENTED")
        d3 = self.node.decisions.create(self.owner, title="t", rationale="r", category="notes")
        self.assertEqual(d3["governance_level"], "AUTONOMOUS")
        d4 = self.node.decisions.create(self.owner, title="t", rationale="r", category="misc")  # unknown category: fail-closed
        self.assertEqual(d4["governance_level"], "HUMAN_APPROVAL_REQUIRED")

    def test_ai_cannot_approve_l3_or_manage_admin(self):
        from ahc_node.errors import Forbidden, GovernanceViolation
        ai = self.make_ai()
        d = self.node.decisions.create(self.owner, title="t", rationale="r", category="constitution", requested_class="CONSTITUTIONAL")
        with self.assertRaises((Forbidden, GovernanceViolation)):
            self.node.decisions.transition(ai, d["id"], expected_version=d["version"], to_status="APPROVED", note=None)
        with self.assertRaises(Forbidden):
            self.node.admin.list_actors(ai)

    def test_audit_fields_used_by_audit_view(self):
        self.node.memory.create(self.owner, title="t", content="c", category="note")
        e = self.node.audit.list(self.owner, after_seq=0, limit=100)["items"][-1]
        for k in ("seq", "ts", "actor_id", "actor_type", "action", "resource_type", "resource_id", "outcome", "hash"):
            self.assertIn(k, e)
        v = self.node.audit.verify(self.owner)
        self.assertTrue(v["ok"])
        self.assertIn("head", v)

    def test_whoami_token_rotation_for_self_keeps_owner_working(self):
        r = self.node.admin.rotate_token(self.owner, "owner")
        from ahc_node.auth import authenticate
        new = authenticate(self.node.db, r["token"], "s-new-session")
        self.assertEqual(new.actor_id, "owner")
