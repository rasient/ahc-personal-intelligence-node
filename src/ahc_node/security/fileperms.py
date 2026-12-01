"""Cross-platform protection of secret files and the data directory.

POSIX (Linux, macOS): owner-only modes (0700 dirs, 0600 files), verified on check.
Windows: POSIX modes are meaningless, so NTFS ACLs are restricted via `icacls`
(inheritance removed, only the current user is granted access). This is best-effort and has NOT
been verified on a real Windows host by the authors; run `ahc-node doctor` to inspect the result.
Network/FAT/exFAT volumes may not support permissions at all; keep the data dir on a local volume.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

IS_WINDOWS = os.name == "nt"


@dataclass(frozen=True)
class Protection:
    ok: bool
    detail: str = ""


def _win_principal() -> str | None:
    user = os.environ.get("USERNAME")
    domain = os.environ.get("USERDOMAIN")
    if not user:
        return None
    return f"{domain}\\{user}" if domain else user


def _win_restrict(path: Path, is_dir: bool) -> Protection:
    principal = _win_principal()
    if principal is None:
        return Protection(False, "cannot determine the current Windows user")
    grant = f"{principal}:(OI)(CI)F" if is_dir else f"{principal}:F"
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", grant],
            check=True, capture_output=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return Protection(False, f"icacls failed ({exc.__class__.__name__})")
    return Protection(True, "NTFS ACL restricted to the current user")


def protect_dir(path: Path) -> Protection:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:
        return _win_restrict(path, True)
    try:
        os.chmod(path, 0o700)
    except OSError as exc:
        return Protection(False, f"chmod failed ({exc.__class__.__name__})")
    return Protection(True, "mode 0700")


def protect_file(path: Path) -> Protection:
    path = Path(path)
    if IS_WINDOWS:
        return _win_restrict(path, False)
    try:
        os.chmod(path, 0o600)
    except OSError as exc:
        return Protection(False, f"chmod failed ({exc.__class__.__name__})")
    return Protection(True, "mode 0600")


def write_private_file(path: Path, data: bytes) -> Protection:
    """Create/overwrite a secret file. On POSIX it is created 0600 from the start (no window in
    which it is world-readable). On Windows it is restricted right after creation."""
    path = Path(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), flags, 0o600)
    try:
        if not IS_WINDOWS:
            os.fchmod(fd, 0o600)  # also fixes a pre-existing, looser file
        os.write(fd, data)
    finally:
        os.close(fd)
    return protect_file(path)


def check_private(path: Path) -> list[str]:
    """Return human-readable warnings; an empty list means 'looks private'."""
    path = Path(path)
    if not path.exists():
        return []
    if IS_WINDOWS:
        try:
            out = subprocess.run(["icacls", str(path)], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return [f"{path}: could not inspect the ACL (icacls unavailable)"]
        broad = ("Everyone", "BUILTIN\\Users", "Authenticated Users", "NT AUTHORITY\\Authenticated Users")
        return [f"{path}: ACL grants access to '{b}'" for b in broad if b in out]
    warnings: list[str] = []
    st = path.stat()
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        warnings.append(f"{path}: not owned by the current user")
    if st.st_mode & 0o077:
        warnings.append(f"{path}: group/other permissions are set (mode {oct(st.st_mode & 0o777)})")
    return warnings
