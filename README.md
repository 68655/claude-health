# 🩺 Claude Health

See how full your Claude Code chat is and how much of your plan you have used, right by the message box. An alarm rings before either runs out, and a handoff lets a new chat carry on from the old one.

```text
Context ████░░░░░░ 38%    5-hour limit █░░░░░░░░░ 12%    Week █████░░░░░ 49%    [Copy handoff]
```

| Bar | What it measures | When it goes down |
|---|---|---|
| 🧡 **Context** | How full this one chat is | When you start a new chat |
| ⏱️ **5-hour limit** | Plan usage in the current 5 hours, across all your chats | When the 5 hours are up |
| 📅 **Week** | Plan usage this week, across all your chats | When the week resets |

It works in the Claude Code terminal and in the Code tab of the Claude desktop app.

## 🧰 What you need

- A Mac. The alarms use macOS notifications.
- Claude Code 2.1.323 or later.
- Python 3. Check with `python3 --version`.
- A Claude subscription, for the 5-hour and week bars. Without one, you still get the context bar.

## 🚀 Install

In a Claude Code terminal session:

```text
/plugin install session-health --marketplace 68655/claude-health
```

Answer `y` to add the marketplace, then choose the user scope so it runs in every chat. It then works in the desktop app too.

In the desktop app only: click **+** next to the message box, then **Plugins**, then **Add marketplace**. Enter `68655/claude-health` and add the plugin.

The plugin is called `session-health` inside Claude Code, because plugin names starting with `claude-` are reserved for Anthropic.

The bars appear after Claude's first reply.

### 🧠 Recommended: Recall

[Recall](https://github.com/FlineDev/Recall), by FlineDev, rebuilds an old chat inside a new one. It is a separate plugin and is not included here. When it is installed, the handoff uses it. When it is not, the handoff points the new chat to the old chat's transcript.

```text
/plugin install recall --marketplace FlineDev/Marketplace
```

### ⚙️ Turn off auto-compact to use the context alarms

By default, Claude Code shortens a long chat by itself. On a model with a 1M window that happens near 400k tokens, so the chat never reaches the 80% alarm. To move to a new chat with a handoff instead, add this to `~/.claude/settings.json`:

```json
{ "autoCompactEnabled": false }
```

With it off, a chat that fills up completely stops until you run `/compact` or start a new one. The alarms are there to warn you first.

## 🔔 Alarms

| What | Rings at | Also does |
|---|---|---|
| Context | 80%, 85%, 88% | Makes the handoff, copies it and shows it by the message box |
| 5-hour limit | 50%, 80%, 99% | Saves a note at 99% |
| Week | 50%, 60%, 80%, 99% | Saves a note at 99% |

Each alarm is a macOS notification with sound and rings once: context per chat, usage per limit window. The notifications come from Script Editor, so allow notifications for it in System Settings.

To change the levels, edit `CONTEXT` and `USAGE` in `scripts/health.py`. If you lower the first level, change `CONTEXT_START` or `USAGE_START` in `hooks/register.tsx` to match.

## 🤝 Handoff

At 80%, or when you press **Copy handoff**:

1. Open a new chat in the folder it names.
2. Paste.
3. Claude restores the old chat and tells you the next steps before changing anything.

Making a handoff replaces what is on your clipboard.

## 🔒 Privacy

- Everything stays on your Mac. The mod makes no model calls and no network calls.
- A handoff saves a word-for-word copy of your own messages from that chat, so your early decisions are not lost. **Anything private you typed is in that copy.**
- The files are in `~/.claude-health`, readable only by your Mac account. Delete that folder at any time.
- It reads the names of the MCP servers in your config files to list them in the handoff file. It does not read or save their keys.

## ⚠️ Limits

- It does not run in cloud, SSH or WSL sessions.
- After a manual `/compact`, context alarms that already rang do not ring again in that chat.
- Restoring a very long chat has had little testing. Check the restored summary before you continue.

## 🧪 Test

These use made-up readings, so they use none of your plan:

```bash
python3 tests/test_health.py
```

```bash
claude plugin test .
```

## 📄 Independent project

Made by a Claude Code user. This project is not affiliated with or endorsed by Anthropic. Claude is Anthropic's trademark. Recall belongs to its own author. Licensed under MIT.
