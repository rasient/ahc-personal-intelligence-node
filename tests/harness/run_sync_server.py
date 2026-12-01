"""TEST-ONLY: serve node A (real create_app + UI) paired with an in-process node B (data dir written next to it).
Seeds A with a project/task/decision graph and writes B's encrypted bundle for A to STATE/incoming.json.
usage: python -I run_sync_server.py WORKDIR PORT   (writes WORKDIR/state.json when ready)"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
if importlib.util.find_spec("fastapi") is None:
    sys.path.insert(0, str(ROOT / "tests" / "compat"))
import uvicorn  # noqa: E402

from ahc_node import bootstrap  # noqa: E402
from ahc_node.api.app import create_app  # noqa: E402
from ahc_node.auth import authenticate  # noqa: E402
from ahc_node.config import Settings  # noqa: E402
from ahc_node.distributed import Distributed  # noqa: E402
from ahc_node.node import Node  # noqa: E402

work, port = Path(sys.argv[1]), int(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
sa = Settings(data_dir=work / "a", port=port, allowed_hosts=("localhost", "127.0.0.1"))
a = Node(sa); a.initialize(); ta = bootstrap.ensure_owner(a.db)
b = Node(Settings(data_dir=work / "b")); b.initialize(); tb = bootstrap.ensure_owner(b.db)
ca, cb = authenticate(a.db, ta, "seed"), authenticate(b.db, tb, "seed")
da, db_ = Distributed(a.db), Distributed(b.db)
ida, idb = da.identify(ca), db_.identify(cb)
da.pair(ca, idb["card"], "PAIR:" + idb["fingerprint"]); db_.pair(cb, ida["card"], "PAIR:" + ida["fingerprint"])

def graph(n, ctx, tag):
    p = n.tasks.create_project(ctx, title=f"{tag}-project"); t1 = n.tasks.create(ctx, title=f"{tag}-first", project_id=p["id"])
    t2 = n.tasks.create(ctx, title=f"{tag}-second", project_id=p["id"]); n.tasks.add_dependency(ctx, t2["id"], depends_on=t1["id"])
    d = n.decisions.create(ctx, title=f"{tag}-decision", rationale="because", category="general")
    l = n.links.create(ctx, src_kind="task", src_id=t2["id"], dst_kind="decision", dst_id=d["id"], relation="source")
    return [{"kind": k, "id": r["id"]} for k, r in [("project", p), ("task", t1), ("task", t2), ("decision", d), ("link", l)]]

graph(a, ca, "alpha")
sel_b = graph(b, cb, "beta")
peer_a = ida["card"]["id"]
prev = db_.bundle_send(cb, peer_a, sel_b, None)
packet = db_.bundle_send(cb, peer_a, sel_b, prev["confirmation"])
(work / "incoming.json").write_text(json.dumps(packet))
(work / "state.json").write_text(json.dumps({"token": ta, "b_token": tb, "peer_b": idb["card"]["id"], "peer_a": peer_a}))
print("ready", flush=True)
uvicorn.run(create_app(sa, a), host="127.0.0.1", port=port, log_level="warning")
