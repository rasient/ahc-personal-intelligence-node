"""Patch Manager: validates an AI-proposed unified diff before it touches any file."""
import re
from .common import GovernanceViolation

MAX_BYTES, MAX_FILES = 200_000, 30
_HDR = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_WEAK_ADD = [r"@pytest\.mark\.(skip|xfail)", r"unittest\.skip", r"\bskipTest\(", r"pytest\.skip\(", r"assert True\b", r"\bxfail\b",
             r"\.only\(", r"\bit\.skip\b", r"test\.skip", r"min_tests\"?\s*[:=]\s*[01]\b"]
_TEST_DEF = re.compile(r"^\-\s*(def test_|async def test_|\s*test\(|\s*it\()")


class PatchReport(dict): pass


def parse(diff: str):
    if len(diff.encode()) > MAX_BYTES: raise GovernanceViolation("patch too large")
    files = {}; cur = None
    for line in diff.splitlines():
        m = _HDR.match(line)
        if m:
            a, b = m.group(1), m.group(2)
            if a != b: raise GovernanceViolation("renames/copies are not accepted in AI patches")
            cur = files.setdefault(b, {"added": [], "removed": [], "binary": False, "mode": None, "deleted": False}); continue
        if cur is None:
            continue
        if line.startswith("GIT binary patch") or line.startswith("Binary files"): cur["binary"] = True
        elif line.startswith(("new mode", "old mode", "new file mode")): cur["mode"] = line
        elif line.startswith("deleted file mode"): cur["deleted"] = True
        elif line.startswith("+") and not line.startswith("+++"): cur["added"].append(line[1:])
        elif line.startswith("-") and not line.startswith("---"): cur["removed"].append(line)
    if not files: raise GovernanceViolation("no files in patch")
    if len(files) > MAX_FILES: raise GovernanceViolation("too many files in patch")
    return files


def analyse(diff: str, gov):
    files = parse(diff)
    for p, f in files.items():
        if f["binary"]: raise GovernanceViolation(f"binary change denied: {p}")
        if f["mode"] and ("120000" in f["mode"] or "100755" in f["mode"]): raise GovernanceViolation(f"symlink/executable-bit change denied: {p}")
        if p.startswith("/") or ".." in p.replace("\\", "/").split("/"): raise GovernanceViolation(f"unsafe path: {p}")
    protected = gov.check_write_set(list(files))     # raises on forbidden/secret paths
    test_files = [p for p in files if p.startswith("tests/") or "/tests/" in p or p.endswith((".test.mjs", ".test.js"))]
    weakening = []
    for p in test_files:
        f = files[p]
        if f["deleted"]: weakening.append(f"{p}: test file deleted")
        removed_defs = sum(1 for l in f["removed"] if _TEST_DEF.match(l)); added_defs = sum(1 for l in f["added"] if re.match(r"\s*(async )?def test_|\s*(test|it)\(", l))
        if removed_defs > added_defs: weakening.append(f"{p}: fewer test definitions ({removed_defs} removed, {added_defs} added)")
        for l in f["added"]:
            if any(re.search(w, l) for w in _WEAK_ADD): weakening.append(f"{p}: weakening construct: {l.strip()[:80]}")
    return PatchReport(files=sorted(files), protected=protected, test_files=test_files, weakening=weakening)
