"""Fake readings only: no usage burned, no notification, no clipboard. Run: python3 tests/test_health.py"""
import json, os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
SCRIPT = Path(__file__).parent.parent / "scripts/health.py"
bad = 0
def check(name, ok, extra=""):
    global bad
    bad += not ok
    print("PASS " if ok else "FAIL ", name, "" if ok else extra)

class Box:
    def __init__(s):
        s.home = Path(tempfile.mkdtemp()); s.t = s.home / "t.jsonl"; s.t.write_text("")
    def send(s, ctx=0, five=None, week=None, sid="s1", r5=3600, r7=86400, window=1_000_000, now=None):
        now = now or time.time(); iso = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now + x))
        lim = [{"kind": k, "percentUsed": p, **({"resetsAt": iso(r)} if r is not None else {})}
               for k, p, r in (("five_hour", five, r5), ("seven_day", week, r7)) if p is not None]
        n = len(s.alarms())
        p = subprocess.run([sys.executable, "-I", str(SCRIPT)], text=True, capture_output=True, input=json.dumps({
            "session_id": sid, "transcript_path": str(s.t), "cwd": "/tmp/my project",
            "context_window": {"total_input_tokens": int(ctx * window / 100), "context_window_size": window}, "rate_limits": lim}),
            env={**os.environ, "CLAUDE_HEALTH_HOME": str(s.home), "CLAUDE_HEALTH_DRY": "1"})
        assert p.returncode == 0, p.stderr
        return [a["title"] for a in s.alarms()[n:]]
    def alarms(s):
        f = s.home / "alarms.jsonl"
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []

b = Box()
rings = {c: b.send(ctx=c) for c in range(70, 100)}
check("context rings at exactly 80, 85, 88", [c for c, r in rings.items() if r] == [80, 85, 88], rings)
check("context resets for a new session", len(b.send(ctx=81, sid="s2")) == 1)
check("79.9% does not ring", Box().send(ctx=79.9) == [])
check("a 200k window uses its own size", len(Box().send(ctx=80, window=200_000)) == 1)
for kind, key, want in (("session", "five", [50, 80, 99]), ("weekly", "week", [50, 60, 80, 99])):
    b = Box(); got = [p for p in range(0, 101) if b.send(**{key: p})]
    check(f"{kind} rings at exactly {want}", got == want, got)
    check(f"{kind} alarms write no handoff", not (b.home / "handoffs").exists() and not (b.home / "clipboard.txt").exists())
    notes = list((b.home / "notes").glob("*")); t = notes[0].read_text() if notes else ""
    check(f"{kind} 99% writes one full note", len(notes) == 1 and all(x in t for x in ("Time:", "Project folder: /tmp/my project", "Session ID: s1", "Transcript:", "Resets:")) and "unknown" not in t, t)
b = Box(); b.send(five=55)
check("a second session does not repeat a usage alarm", b.send(five=56, sid="s2") == [])
check("reset time wobbling by a minute does not ring again", b.send(five=56, r5=3660) == [])
check("a new window rings again", len(b.send(five=51, r5=3600 + 18000)) == 1)
check("an old window from an idle session is ignored", b.send(five=99, r5=3600) == [])
check("a window that already ended is ignored", Box().send(five=99, r5=-60) == [])
check("a jump from 45 to 85 rings once", (b := Box()).send(five=45) == [] and len(b.send(five=85)) == 1 and b.send(five=85) == [])
check("no usage figures yet is fine", Box().send(ctx=5) == [])
check("a missing reset time still rings once", (b := Box()).send(five=60, r5=None) != [] and b.send(five=61, r5=None) == [])
b = Box(); r = b.send(ctx=90, five=99, week=99)
check("context and both limits ring together", len(r) == 3, r)
b = Box()
with ThreadPoolExecutor(8) as ex: list(ex.map(lambda i: b.send(five=60, sid=f"p{i}"), range(8)))
check("eight sessions at once ring once", len(b.alarms()) == 1, len(b.alarms()))

b = Box(); H = {"kind": "human"}
u = lambda c, **k: {"type": "user", "uuid": str(len(rows)), "timestamp": "2026-01-01T10:00:00Z", "message": {"content": c}, **k}
rows = []
for r in (("first decision: use blue", dict(origin=H)), ([{"type": "text", "text": "<system-reminder>\nnoise\n</system-reminder>"}, {"type": "text", "text": "after reminder"}, {"type": "image"}], dict(origin=H)),
          ("caveat noise", dict(isMeta=True)), ("summary noise", dict(isCompactSummary=True)), ("agent noise", dict(origin={"kind": "peer"})),
          ("subagent noise", dict(isSidechain=True)), ([{"type": "tool_result", "content": "tool noise"}], {}), ("<command-name>noise", {}), ("old version message", {}),
          ([{"type": "tool_result", "content": "x"}], dict(toolUseResult={"answers": {"Colour?": "Green"}}))): rows.append(u(r[0], **r[1]))
q = {"type": "attachment", "timestamp": "2026-01-01T11:00:00Z", "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": H, "source_uuid": "q1", "prompt": [{"type": "text", "text": "sent mid-task"}]}}
rows += [q, q]
b.t.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n{broken")
b.send(ctx=80); m = (b.home / "messages/s1.md").read_text()
check("saves typed, mid-task, old-version and picked answers", all(x in m for x in ("use blue", "after reminder", "[image]", "old version message", "Green")) and m.count("sent mid-task") == 1, m)
check("leaves out tool, agent and system text", "noise" not in m, m)
c = (b.home / "clipboard.txt").read_text(); h = (b.home / "handoffs/s1.md").read_text()
check("handoff names the session, folder and messages file", "s1" in c and "messages/s1.md" in c and "Before changing anything" in c and "/tmp/my project" in h and "MCP servers" in h, c + h)
check("the notification names the file and /context", "s1.md" in b.alarms()[0]["body"] and "/context" in b.alarms()[0]["body"])
rows.append(u("later decision", origin=H)); b.t.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in rows)); b.send(ctx=85)
check("85% refreshes the messages file", "later decision" in (b.home / "messages/s1.md").read_text())
check("files are readable by you alone", all(p.stat().st_mode & 0o77 == 0 for p in b.home.rglob("*") if p != b.t))
b = Box(); b.t.write_text(json.dumps(u("word " * 40000, origin=H), separators=(",", ":"))); b.send(ctx=80)
check("a huge messages file is searched, not read whole", "don't read it whole" in (b.home / "clipboard.txt").read_text())
r = subprocess.run([sys.executable, "-I", str(SCRIPT)], text=True, capture_output=True, env={**os.environ, "CLAUDE_HEALTH_HOME": tempfile.mkdtemp(), "CLAUDE_HEALTH_DRY": "1"},
    input=json.dumps({"session_id": "s9", "transcript_path": str(b.t), "cwd": "/tmp/p", "handoff": True, "context_window": {"total_input_tokens": 1, "context_window_size": 100}, "rate_limits": [{"kind": "five_hour", "percentUsed": 1, "resetsAt": "2030-01-01T00:00:00Z"}]}))
o = json.loads(r.stdout)
check("the panel button gets a handoff below 80%, with reset times", "s9" in o["handoff"]["text"] and o["handoff"]["folder"] == "/tmp/p" and o["resets"]["five_hour"], o)
b = Box(); b.t.unlink()
check("a missing transcript still rings", len(b.send(ctx=80)) == 1)
print(f"\n{bad} failed"); sys.exit(bool(bad))
