import re
import threading
import time


def valid_host(values, allowed, port):
    if len(values) != 1:
        return False
    try:
        raw = values[0].decode("ascii")
    except UnicodeError:
        return False
    m = re.fullmatch(r"(\[::1\]|[A-Za-z0-9.-]+)(?::([0-9]{1,5}))?", raw)
    if not m:
        return False
    host, supplied = m.groups()
    return (not host.endswith(".") and ".." not in host and host.lower() in allowed
            and (supplied is None or supplied == str(port)))


class Bucket:
    def __init__(self):
        self.entries = {}
        self.lock = threading.Lock()

    def take(self, key, capacity):
        now = time.monotonic()
        with self.lock:
            if len(self.entries) >= 4096 and key not in self.entries:
                self.entries = {k:v for k,v in self.entries.items() if now-v[1] < 120}
                if len(self.entries) >= 4096:
                    return False
            tokens, last = self.entries.get(key, (capacity, now))
            tokens = min(capacity, tokens + (now-last)*capacity/60)
            self.entries[key] = (max(0, tokens-1) if tokens >= 1 else tokens, now)
            return tokens >= 1
