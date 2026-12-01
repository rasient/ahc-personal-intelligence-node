"""Command line: init, serve, backup, restore, verify-backup, verify-audit, reset-owner-token, doctor."""
from __future__ import annotations

import argparse
import platform
import sqlite3
import sys
from pathlib import Path

from . import __version__, audit, bootstrap, migrator
from .auth import system_context
from .backup import create_backup, restore_backup, verify_backup
from .security import keystore
from .config import DEFAULT_HOST, DEFAULT_PORT, Settings, is_loopback, load_settings
from .errors import AHCError
from .node import Node
from .security import fileperms


def _settings(args, **extra) -> Settings:
    return load_settings(data_dir=args.data_dir, **extra)


def cmd_capabilities(args) -> int:
    import json
    from .platform_adapter import capabilities
    print(json.dumps(capabilities(), indent=2))
    return 0


def cmd_init(args) -> int:
    s = _settings(args)
    node = Node(s)
    node.initialize()
    token = bootstrap.ensure_owner(node.db)
    if token is None:
        print(f"Already initialised: {s.data_dir}\nLost the owner token? Run: ahc-node reset-owner-token")
        return 0
    res = fileperms.write_private_file(s.token_path, (token + "\n").encode())
    print(f"Initialised {s.data_dir}")
    print(f"Owner token written to: {s.token_path}  ({res.detail})")
    if not res.ok:
        print("WARNING: could not restrict the token file permissions; protect it manually.", file=sys.stderr)
    print("The token is not printed and is stored only as a hash in the database.")
    return 0


def cmd_reset_owner_token(args) -> int:
    s = _settings(args)
    node = Node(s)
    node.initialize()
    token = bootstrap.reset_owner_token(node.db)
    res = fileperms.write_private_file(s.token_path, (token + "\n").encode())
    print(f"New owner token written to {s.token_path} ({res.detail}); old tokens revoked.")
    return 0


def cmd_serve(args) -> int:
    s = _settings(args, host=args.host, port=args.port, allow_remote=False)
    if not is_loopback(s.host):
        # 0.4.0: say plainly what happens. The REST API is loopback-only in this release; --allow-remote is
        # accepted for backward compatibility but has NO effect. Use `listen-sync` for the private device channel.
        print("error: the REST API only binds to loopback (127.0.0.1 / ::1) in this release; "
              "--allow-remote has no effect. Reach it remotely through your own SSH tunnel, or use "
              "`listen-sync` for the encrypted device-to-device channel.", file=sys.stderr)
        return 2
    try:
        import uvicorn
        from .api.app import create_app
    except ImportError as exc:
        print(f"error: the REST API needs its dependencies ({exc.name}). Install with: pip install -e .",
              file=sys.stderr)
        return 3
    app = create_app(s)
    uvicorn.run(app, host=s.host, port=s.port, log_level="info", access_log=False, proxy_headers=False)
    return 0


def cmd_private_backup(args):
    import getpass
    from .private_backup import create_private_backup, open_private_backup
    from .storage import require_supported_storage
    require_supported_storage()
    if args.cmd == 'restore-encrypted' and not args.yes:
        print('Stop the server and repeat with --yes.', file=sys.stderr)
        return 2
    password = getpass.getpass('Backup passphrase: ')
    if args.cmd == 'backup-encrypted':
        if password != getpass.getpass('Repeat passphrase: '):
            return 2
        s = _settings(args)
        node = Node(s)
        node.initialize()
        path, manifest = create_private_backup(node.db, Path(args.dest) if args.dest else s.backup_dir, password)
        with node.db.write() as conn:
            audit.append(conn, system_context('cli'), 'backup.create', 'backup', None,
                         detail={'backup_file': path.name, 'head_seq': manifest['audit_head']['seq']})
        print(f'Encrypted backup written: {path}')
    else:
        target = _settings(args).db_path if args.cmd == 'restore-encrypted' else None
        open_private_backup(Path(args.archive), password, target=target)
        print('OK')
    return 0


def cmd_backup(args) -> int:
    s = _settings(args)
    node = Node(s)
    node.initialize()
    dest = Path(args.dest) if args.dest else s.backup_dir
    path, manifest = create_backup(node.db, dest)
    with node.db.write() as conn:
        audit.append(conn, system_context("cli"), "backup.create", "backup", None,
                     detail={"backup_file": path.name, "head_seq": manifest["audit_head"]["seq"]})
    print(f"Backup written: {path}\nSHA-256 of database: {manifest['db_sha256']}")
    return 0


def cmd_verify_backup(args) -> int:
    m = verify_backup(Path(args.archive))
    print(f"OK: schema v{m['schema_version']}, created {m['created_at']}, audit head seq {m['audit_head']['seq']}, "
          f"audit chain ok at backup time: {m.get('audit_chain_ok')}")
    return 0


def cmd_restore(args) -> int:
    s = _settings(args)
    if not args.yes:
        print("Restore replaces the live database (the old one is kept as *.pre-restore-*). "
              "Stop the server first. Re-run with --yes to proceed.", file=sys.stderr)
        return 2
    r = restore_backup(Path(args.archive), s.db_path, allow_broken_audit=args.allow_broken_audit)
    print(f"Restored. Previous database kept at: {r['previous_db']}")
    print("Note: tokens issued after the backup was taken no longer exist in the restored database.")
    return 0


def cmd_verify_audit(args) -> int:
    s = _settings(args)
    node = Node(s)
    node.initialize()
    with node.db.read() as conn:
        r = audit.verify_chain(conn)
    print(f"audit chain: {'OK' if r.ok else 'BROKEN'}; entries checked: {r.checked}")
    print(f"head: seq={r.head_seq} hash={r.head_hash}")
    print("Store the head hash somewhere the node cannot write to; it is your tamper anchor.")
    if not r.ok:
        print(f"first problem at seq {r.error_seq}: {r.error}", file=sys.stderr)
        return 1
    return 0


def cmd_doctor(args) -> int:
    s = _settings(args)
    print(f"ahc-node {__version__} | Python {platform.python_version()} | {platform.system()} {platform.machine()}")
    print(f"SQLite {sqlite3.sqlite_version}")
    c = sqlite3.connect(":memory:")
    try:
        c.execute("CREATE VIRTUAL TABLE t USING fts5(a)")
        print("FTS5: available")
    except sqlite3.Error:
        print("FTS5: MISSING (required)", file=sys.stderr)
        return 1
    finally:
        c.close()
    print(f"data dir: {s.data_dir}\nschema target version: {migrator.latest_version()}")
    warnings: list[str] = []
    for p in (s.data_dir, s.db_path, s.token_path, s.backup_dir):
        warnings += fileperms.check_private(p)
    for w in warnings:
        print(f"WARNING: {w}")
    print("file protection:", "OK" if not warnings else f"{len(warnings)} warning(s)")
    print(f"default bind: {DEFAULT_HOST}:{DEFAULT_PORT} (loopback only)")
    from .backup import intent_pending
    if intent_pending(s.db_path):
        print("WARNING: an interrupted restore is pending; run 'ahc-node init' to complete it")
    active = [r["name"] for r in keystore.describe(s.db_path.with_suffix(".device-key")) if r["active"]]
    print("vault protection:", active[0] if active else "no vault yet", "(software only; hardware key stores are NOT implemented)")
    print("database encryption at rest: NOT available in this release (use full-disk encryption)")
    return 0


def cmd_vault(args) -> int:
    from .security.vault import Vault
    s = _settings(args)
    path = s.db_path.with_suffix(".device-key")
    if args.cmd == "vault-status":
        for r in keystore.describe(path):
            print(f"{r['name']:22} implemented={r['implemented']!s:5} active={r['active']!s:5} hardware_backed={r['hardware_backed']} - {r['protection']}")
        return 0
    if not path.exists():
        print("No device vault exists yet.", file=sys.stderr); return 1
    passphrase = keystore.passphrase_from_environment()
    if not passphrase:
        print(f"Set {keystore.ENV} or {keystore.ENV_FILE} (>= 12 characters) first.", file=sys.stderr); return 2
    plain = Vault(path, passphrase="")   # empty string: read as unprotected, do not pick the environment up
    plain.protect(passphrase)
    print("Vault is now passphrase-protected (software only, not hardware backed). Keep the passphrase: there is no recovery.")
    return 0


def cmd_envelope(args):
    import getpass
    from .security.envelope import encrypt, decrypt, MAX
    import os
    source = Path(args.source)
    if source.stat().st_size > MAX + 52:
        print("Input too large", file=sys.stderr); return 2
    password = getpass.getpass("Passphrase: ")
    if args.cmd == "encrypt-file" and password != getpass.getpass("Repeat passphrase: "):
        print("Passphrases differ", file=sys.stderr); return 2
    try:
        result = (encrypt if args.cmd == "encrypt-file" else decrypt)(source.read_bytes(), password)
        dest = Path(args.destination)
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(result)
            if not fileperms.protect_file(dest).ok:
                raise OSError("file protection failed")
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
    except (ValueError, OSError):
        print("Encryption/decryption failed; check input, passphrase and destination", file=sys.stderr); return 2
    print("Output written; original file retained.")
    return 0


def cmd_listen_sync(args):
    import getpass
    from .connected import receiver
    s = _settings(args)
    node = Node(s); node.initialize()
    token = getpass.getpass("Local owner token: ")
    server, pin = receiver(node.db, token, args.host, args.port, args.allowed, args.confirmation)
    print("TLS certificate SHA256:", pin, flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
    return 0


def cmd_client(args):
    import getpass, json
    from . import client_access as ca
    node=Node(_settings(args)); node.initialize()
    token=getpass.getpass("Local owner token: ")
    if args.cmd == "client-issue":
        print(json.dumps(ca.issue(node.db,token,args.peer,args.resource,args.confirmation,args.public_key)))
    elif args.cmd == "client-revoke":
        ca.revoke(node.db,token,args.id)
    elif args.cmd == "client-list":
        print(json.dumps(ca.sessions(node.db,token)))
    else:
        server=ca.server(node.db,token,args.host,args.port,args.peer,args.cert,args.key,args.confirmation)
        print("Private HTTPS client listener started",flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ahc-node", description="AHC Personal Intelligence Node")
    p.add_argument("--data-dir", default=None, help="data directory (default: per-OS location, or $AHC_DATA_DIR)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create the database and the owner token").set_defaults(fn=cmd_init)
    sub.add_parser("reset-owner-token", help="issue a new owner token (local recovery)").set_defaults(fn=cmd_reset_owner_token)
    sv = sub.add_parser("serve", help="run the REST API (loopback by default)")
    sv.add_argument("--host", default=DEFAULT_HOST)
    sv.add_argument("--port", type=int, default=DEFAULT_PORT)
    sv.add_argument("--allow-remote", action="store_true", help="DEPRECATED, no effect: the REST API is loopback-only")
    sv.set_defaults(fn=cmd_serve)
    ls = sub.add_parser("listen-sync", help="explicit private TLS sync receiver")
    ls.add_argument("--host", required=True)
    ls.add_argument("--allowed", required=True)
    ls.add_argument("--port", type=int, default=8766)
    ls.add_argument("--confirmation", required=True)
    ls.set_defaults(fn=cmd_listen_sync)
    ci=sub.add_parser("client-issue"); ci.add_argument("--peer",required=True); ci.add_argument("--resource",required=True); ci.add_argument("--confirmation",required=True); ci.add_argument("--public-key"); ci.set_defaults(fn=cmd_client)
    cr=sub.add_parser("client-revoke"); cr.add_argument("id"); cr.set_defaults(fn=cmd_client)
    sub.add_parser("client-list").set_defaults(fn=cmd_client)
    sub.add_parser("vault-status", help="show key protection levels (honest: no hardware backing)").set_defaults(fn=cmd_vault)
    sub.add_parser("vault-protect", help="wrap the device vault with a passphrase from the environment").set_defaults(fn=cmd_vault)
    cl=sub.add_parser("listen-client"); cl.add_argument("--host",required=True); cl.add_argument("--peer",required=True); cl.add_argument("--port",type=int,default=8767); cl.add_argument("--cert",required=True); cl.add_argument("--key",required=True); cl.add_argument("--confirmation",required=True); cl.set_defaults(fn=cmd_client)
    eb = sub.add_parser("backup-encrypted"); eb.add_argument("--dest"); eb.set_defaults(fn=cmd_private_backup)
    ev = sub.add_parser("verify-encrypted-backup"); ev.add_argument("archive"); ev.set_defaults(fn=cmd_private_backup)
    er = sub.add_parser("restore-encrypted"); er.add_argument("archive"); er.add_argument("--yes", action="store_true"); er.set_defaults(fn=cmd_private_backup)
    b = sub.add_parser("backup", help="create a verified backup archive")
    b.add_argument("--dest", default=None)
    b.set_defaults(fn=cmd_backup)
    vb = sub.add_parser("verify-backup", help="verify an archive without restoring")
    vb.add_argument("archive")
    vb.set_defaults(fn=cmd_verify_backup)
    r = sub.add_parser("restore", help="restore from an archive (stop the server first)")
    r.add_argument("archive")
    r.add_argument("--yes", action="store_true")
    r.add_argument("--allow-broken-audit", action="store_true")
    r.set_defaults(fn=cmd_restore)
    sub.add_parser("verify-audit", help="verify the audit hash chain and print the head").set_defaults(fn=cmd_verify_audit)
    sub.add_parser("capabilities", help="local platform capability report").set_defaults(fn=cmd_capabilities)
    sub.add_parser("doctor", help="environment and file-protection check").set_defaults(fn=cmd_doctor)
    for name in ("encrypt-file", "decrypt-file"):
        ep = sub.add_parser(name)
        ep.add_argument("source")
        ep.add_argument("destination")
        ep.set_defaults(fn=cmd_envelope)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except AHCError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
