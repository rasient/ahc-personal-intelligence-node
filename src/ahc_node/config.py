"""Configuration. Secure defaults: loopback only, data outside any repository."""
from __future__ import annotations

import ipaddress
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ConfigError

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1")


def default_data_dir(env=os.environ) -> Path:
    from .platform_adapter import adapter
    return adapter().data_dir(env, Path.home())


def is_loopback(host: str) -> bool:
    h = host.strip().strip("[]").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    allow_remote: bool = False
    allowed_hosts: tuple[str, ...] = field(default=DEFAULT_ALLOWED_HOSTS)

    def __post_init__(self):
        if not self.allow_remote and not is_loopback(self.host):
            raise ConfigError(
                "The REST API only binds to loopback addresses in this release (no TLS). "
                "--allow-remote has no effect; use an SSH tunnel, or `listen-sync` for device-to-device sync."
            )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ahc.db"

    @property
    def token_path(self) -> Path:
        return self.data_dir / "owner.token"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"


def load_settings(env=os.environ, **overrides) -> Settings:
    data_dir = Path(overrides.pop("data_dir", None) or default_data_dir(env))
    hosts = env.get("AHC_ALLOWED_HOSTS")
    kwargs = dict(overrides)
    if hosts:
        kwargs["allowed_hosts"] = tuple(h.strip().lower() for h in hosts.split(",") if h.strip())
    return Settings(data_dir=data_dir, **kwargs)
