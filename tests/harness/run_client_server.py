"""TEST-ONLY: start the REAL client gateway (client_access.server) over TLS 1.3 with a throw-away self-signed certificate.
usage: python -I run_client_server.py DATA_DIR PORT STATE_FILE   (writes {"token_file":...} once listening)"""
import datetime
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from ahc_node import bootstrap, client_access as ca  # noqa: E402
from ahc_node.config import Settings  # noqa: E402
from ahc_node.node import Node  # noqa: E402

data, port, state = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
node = Node(Settings(data_dir=data)); node.initialize()
owner = bootstrap.ensure_owner(node.db)
from ahc_node.auth import authenticate  # noqa: E402
ctx = authenticate(node.db, owner, "seed")
node.memory.create(ctx, title="gateway-visible-memory", content="x", category="note", sensitivity=0)
node.memory.create(ctx, title="secret-sensitive-memory", content="y", category="note", sensitivity=2)
key = ec.generate_private_key(ec.SECP256R1()); name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1)).not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(__import__("ipaddress").ip_address("127.0.0.1"))]), False)
        .sign(key, hashes.SHA256()))
kp, cp = data / "gw.key", data / "gw.crt"
kp.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())); os.chmod(kp, 0o600)
cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
srv = ca.server(node.db, owner, "127.0.0.1", port, "127.0.0.1", str(cp), str(kp), f"LISTEN-CLIENT:127.0.0.1:{port}:127.0.0.1")
state.write_text(json.dumps({"owner": owner}))
print("listening", flush=True)
srv.serve_forever()
