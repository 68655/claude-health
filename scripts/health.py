#!/usr/bin/env python3
"""Claude Health: rings when context or plan usage crosses a level.

Reads one JSON reading on stdin. Makes no model or network calls.
CLAUDE_HEALTH_HOME moves the data folder. CLAUDE_HEALTH_DRY=1 records alarms
in alarms.jsonl and leaves notifications and the clipboard alone (for tests).
"""
import fcntl, json, os, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path

CONTEXT = (80, 85, 88)
USAGE = {"five_hour": ("5-hour limit", (50, 80, 99)), "seven_day": ("Weekly usage", (50, 60, 80, 99))}
HOME = Path(os.environ.get("CLAUDE_HEALTH_HOME") or Path.home() / ".claude-health")
DRY = os.environ.get("CLAUDE_HEALTH_DRY") == "1"
CLAUDE = Path.home() / ".claude"
BIG = 40_000  # tokens: above this, the new session searches my messages instead of reading them all
SLACK = 600  # seconds: two reset times closer than this are the same window


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def log(text):
    with open(HOME / "log.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")


def notify(title, body):
    if DRY:
        with open(HOME / "alarms.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"title": title, "body": body}) + "\n")
    else:
        script = 'on run a\ndisplay notification (item 2 of a) with title (item 1 of a) sound name "Glass"\nend run'
        subprocess.run(["/usr/bin/osascript", "-e", script, title, body], check=True, timeout=10, capture_output=True)
    log(f"ALARM {title} | {body}")


def copy(text):
    if DRY:
        write(HOME / "clipboard.txt", text)
    else:
        env = {**os.environ, "LANG": "en_US.UTF-8"}
        subprocess.run(["/usr/bin/pbcopy"], input=text.encode(), check=True, timeout=10, env=env)


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def seconds(value):
    """A reset time as epoch seconds, from ISO text or a number."""
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def crossed(percent, levels, rung):
    """The highest level reached that has not rung, or None. A jump rings once."""
    top = max((n for n in levels if percent >= n), default=0)
    return top if top > rung else None


def mcp_names(cwd):
    main = load(Path.home() / ".claude.json")
    sources = [main, (main.get("projects") or {}).get(cwd) or {}, load(Path(cwd) / ".mcp.json"),
               load(Path.home() / "Library/Application Support/Claude/claude_desktop_config.json")]
    return sorted({name for s in sources for name in (s.get("mcpServers") or {})}, key=str.lower)


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") if p.get("type") == "text" else "[image]"
                     for p in content or [] if isinstance(p, dict) and p.get("type") in ("text", "image"))


def my_messages(transcript):
    """Every message the person typed, and every answer they picked, in order."""
    out, seen = [], set()
    with open(transcript, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"type":"user"' not in line and "queued_command" not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain") or d.get("isCompactSummary"):
                continue
            a = d.get("attachment") or {}
            if d.get("type") == "user":
                answers = (d.get("toolUseResult") or {}).get("answers") if isinstance(d.get("toolUseResult"), dict) else None
                if isinstance(answers, dict) and answers:
                    body, src, meta = "\n".join(f"(asked: {q}) {v}" for q, v in answers.items()), {"kind": "human"}, False
                else:
                    content = (d.get("message") or {}).get("content")
                    if isinstance(content, list) and any(isinstance(p, dict) and p.get("type") == "tool_result" for p in content):
                        continue
                    body, src, meta = text_of(content), d.get("origin"), d.get("isMeta")
                key = d.get("uuid")
            elif a.get("type") == "queued_command" and a.get("commandMode") == "prompt":
                body, src, meta, key = text_of(a.get("prompt")), a.get("origin"), a.get("isMeta"), a.get("source_uuid")
            else:
                continue
            body = re.sub(r"<system-reminder>.*?</system-reminder>", "", body, flags=re.S).strip()
            if meta or not body or (key and key in seen):
                continue
            if src:
                if src.get("kind") != "human":
                    continue
            elif body.startswith(("<", "[Request interrupted")):
                continue
            seen.add(key)
            out.append(((d.get("timestamp") or "")[:16].replace("T", " "), body))
    return out


def recall_installed():
    return any(k.lower().startswith("recall@") for k in (load(CLAUDE / "plugins/installed_plugins.json").get("plugins") or {}))


def fullness(r):
    size = r["context_window"].get("context_window_size") or 0
    return 100 * (r["context_window"].get("total_input_tokens") or 0) / size if size else 0


def handoff(r, percent):
    """Saves the messages and the handoff. Returns the file, the MCP names and the text to paste."""
    sid = r["session_id"]
    saved = HOME / "messages" / f"{sid}.md"
    try:
        msgs = my_messages(r["transcript_path"])
        write(saved, f"# My messages from session {sid}\n\nWord for word, oldest first. Times are UTC.\n\n"
              + "\n\n".join(f"## {i}. {t}\n\n{b}" for i, (t, b) in enumerate(msgs, 1)) + "\n")
    except OSError as err:
        saved = None
        log(f"could not save messages: {err}")
    lines = [f"/recall:session {sid}"] if recall_installed() else [
        f"Continue my earlier session {sid}. Recall is not installed, so use its transcript: {r['transcript_path']}"]
    if saved:
        size = saved.stat().st_size // 3  # roughly three bytes a token, as Recall counts
        lines.append(f"Also read all of {saved}: my own messages from that session, word for word." if size <= BIG else
                     f"{saved} holds my own messages from that session, word for word. It is about {size:,} tokens, "
                     "so don't read it whole: read the start, then search it for my decisions and rules.")
    lines.append("Read the restored context, then continue from the next steps. Before changing anything, tell me what they are.")
    paste = "\n".join(lines) + "\n"
    names = mcp_names(r["cwd"])
    path = HOME / "handoffs" / f"{sid}.md"
    write(path, f"{paste}\n---\nOnly the text above is on the clipboard.\n\n"
          f"Start the new session in: {r['cwd']}\nTranscript: {r['transcript_path']}\n"
          f"Context: {percent:.0f}% at {datetime.now():%Y-%m-%d %H:%M}\n"
          f"MCP servers in your config files: {', '.join(names) or 'none'}\n"
          "Connectors from claude.ai are not in those files. Run /context to see what each one costs.\n")
    return path, names, paste


def context_alarm(r, state, reply):
    percent = fullness(r)
    rung = state["context"].get(r["session_id"], {}).get("rung", 0)
    level = crossed(percent, CONTEXT, rung)
    if not level:
        return
    path, names, paste = handoff(r, percent)
    copy(paste)
    reply["handoff"] = {"text": paste.strip(), "folder": r["cwd"]}
    lead = {80: "Handoff copied", 85: "Handoff refreshed and copied", 88: "Last warning: move to a new session now"}[level]
    notify(f"Context {percent:.0f}% full: {Path(r['cwd']).name}",
           f"{lead}. {path.name}. Run /context to see what {len(names)} MCP servers cost: {', '.join(names)}")
    state["context"][r["session_id"]] = {"rung": level, "at": time.time()}


def usage_alarm(r, limit, state):
    name, levels = USAGE[limit["kind"]]
    percent, reset, now = limit.get("percentUsed") or 0, seconds(limit.get("resetsAt")), time.time()
    if reset and reset < now:
        return  # an idle session still showing a window that has ended
    old = state["usage"].get(limit["kind"], {"reset": None, "rung": 0})
    if reset and old["reset"] and reset < old["reset"] - SLACK:
        return  # older than the window already seen
    if reset and (not old["reset"] or reset > old["reset"] + SLACK) or old["reset"] and old["reset"] < now:
        old = {"reset": reset, "rung": 0}
    level = crossed(percent, levels, old["rung"])
    when = datetime.fromtimestamp(reset).strftime("%a %d %b %H:%M") if reset else "unknown"
    if level == 99:
        note = HOME / "notes" / f"{datetime.now():%Y-%m-%d-%H%M%S}-{limit['kind']}.md"
        write(note, f"{name} reached {percent:.0f}%\n\nTime: {datetime.now():%Y-%m-%d %H:%M:%S}\nProject folder: {r['cwd']}\n"
              f"Session ID: {r['session_id']}\nTranscript: {r['transcript_path']}\nResets: {when}\n")
        notify(f"{name} {percent:.0f}%: stop now", f"Resets {when}. Note saved: {note.name}")
    elif level:
        notify(f"{name} {percent:.0f}%", f"Resets {when}.")
    state["usage"][limit["kind"]] = {**old, "rung": level or old["rung"]}


def resets(r):
    out = {}
    for l in r.get("rate_limits") or []:
        t = seconds(l.get("resetsAt"))
        if t:
            d = datetime.fromtimestamp(t)
            out[l["kind"]] = d.strftime("%H:%M" if d.date() == datetime.now().date() else "%a %H:%M")
    return out


def main():
    os.umask(0o077)  # these files hold your messages: readable by you alone
    HOME.mkdir(parents=True, exist_ok=True)
    r = json.load(sys.stdin)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", r["session_id"]):
        raise ValueError("bad session id")
    with open(HOME / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # several sessions can report at once
        state = {"context": {}, "usage": {}, "seen": {}, **load(HOME / "state.json")}
        if r["session_id"] not in state["seen"]:
            log(f"watching {r['session_id']} in {r['cwd']}: " + (", ".join(
                f"{l['kind']} {l['percentUsed']}%" for l in r.get("rate_limits") or []) or "no usage figures yet"))
        state["seen"][r["session_id"]] = time.time()
        failed = None
        reply = {"recall": recall_installed(), "resets": resets(r), "handoff": None}
        jobs = [lambda: context_alarm(r, state, reply)] + [
            lambda l=l: usage_alarm(r, l, state) for l in r.get("rate_limits") or [] if l.get("kind") in USAGE]
        if r.get("handoff"):  # the row's button: the app copies the text itself
            jobs.append(lambda: reply.update(handoff={"text": handoff(r, fullness(r))[2].strip(), "folder": r["cwd"]}))
        for job in jobs:  # one failing alarm must not silence the others
            try:
                job()
            except Exception as err:
                failed = err
                log(f"FAILED {type(err).__name__}: {err}")
        old = time.time() - 60 * 86400
        state["seen"] = {k: v for k, v in state["seen"].items() if v > old}
        state["context"] = {k: v for k, v in state["context"].items() if v["at"] > old}
        write(HOME / "state.json", json.dumps(state, indent=1))
    if failed:
        raise failed
    print(json.dumps(reply))  # what the row shows


if __name__ == "__main__":
    main()
