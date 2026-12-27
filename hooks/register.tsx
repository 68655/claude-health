import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderSurface, SessionContextUsage, SessionRateLimit } from 'claude-code'

import type { Extra, Reading } from '../types'

// The first level of each kind. Below these there is nothing to ring, so the
// script is not started. The script holds the full list and decides.
const CONTEXT_START = 80
const USAGE_START = 50
const NAMES: Record<string, string> = { five_hour: '5-hour limit', seven_day: 'Week' }

const reading = atom({ plugin: 'session-health', key: 'reading' } as const, { context: null, limits: [] }, { shape: 'r1' })
const extra = atom({ plugin: 'session-health', key: 'extra' } as const, { recall: false, resets: {}, handoff: null }, { shape: 'x1' })

type Usage = { context: SessionContextUsage; rateLimits: SessionRateLimit[] }

const summary = (u: Usage): Reading => ({
  context: u.context.tokens && u.context.window ? (u.context.tokens / u.context.window) * 100 : null,
  limits: u.rateLimits.filter(l => l.kind in NAMES).map(l => ({ kind: l.kind, percent: l.percentUsed })),
})

/** Runs the local script on one reading. With `handoff`, it also makes a handoff now. */
async function runScript($: EngineInterface, u: Usage, handoff = false): Promise<Extra> {
  const [id, info, root] = await Promise.all([$.session.id(), $.session.info(), $.session.root()])
  const r = await $.process.run(['/usr/bin/env', 'python3', '-I', `${$.plugin.root}/scripts/health.py`], {
    env: { PATH: '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin' },
    stdin: JSON.stringify({
      session_id: id, transcript_path: info.transcriptPath, cwd: root, handoff,
      context_window: { total_input_tokens: u.context.tokens ?? 0, context_window_size: u.context.window },
      rate_limits: u.rateLimits.filter(l => l.kind in NAMES),
    }),
  })
  if (r.exitCode !== 0) throw new Error(r.stderr.slice(-200))
  const said = JSON.parse(r.stdout) as Extra
  return update($, extra, old => ({ ...said, handoff: said.handoff ?? old.handoff }))
}

/** Makes a fresh handoff and puts it on the clipboard. */
async function copyHandoff($: EngineInterface, surface: RenderSurface) {
  try {
    const made = (await runScript($, await $.session.usage(), true)).handoff
    if (!made) throw new Error('no handoff came back')
    const put = await $.ui.copy({ text: made.text, surface })
    $.ui.toast(put.isCopied ? 'Handoff copied. Paste it in a new chat.' : 'Handoff made, but not copied. Select its text instead.')
  } catch (err) {
    $.ui.toast(`Could not make the handoff: ${String(err).slice(0, 200)}`)
  }
}

export const register: Register = on => {
  let last = ''
  let hasFailed = false

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    try {
      const now = summary(await $.session.usage())
      await update($, reading, old => (now.context === null && now.limits.length === 0 ? old : now))
    } catch {
      // No figures before the first reply: the row stays away until then.
    }
    return started
  })

  on('session.measure', async ($, e, next) => {
    const now = summary(e)
    await update($, reading, () => now)
    // Whole points above the first level, plus the reset time of each window.
    const mark = (n: number, start: number) => (n >= start ? Math.floor(n) : 0)
    const key = [
      mark(now.context ?? 0, CONTEXT_START),
      ...e.rateLimits.filter(l => l.kind in NAMES).map(l => `${l.kind}:${mark(l.percentUsed, USAGE_START)}:${l.resetsAt ?? ''}`),
    ].join('|')
    // The first reading always goes through: it logs that this session is watched.
    if (key !== last) {
      try {
        await runScript($, e)
        last = key
      } catch (err) {
        // Said once per chat; the bars keep working without the alarms.
        if (!hasFailed) $.ui.toast(`Claude Health alarms could not run: ${String(err).slice(0, 200)}`)
        hasFailed = true
      }
    }
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const { context, limits } = await read($, reading)
    if (e.props.hasSurvey || (context === null && limits.length === 0)) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const { handoff } = await read($, extra)
    const isTerminal = e.surface === 'terminal'

    const meter = (name: string, percent: number) => (
      <Box gap="sm" alignItems="center">
        <Text dimColor>{name}</Text>
        <Box width={10} height={isTerminal ? 1 : 0.3} backgroundColor={isTerminal ? 'userMessageBackground' : 'promptBorder'}>
          <Box width={`${Math.max(0, Math.min(100, Math.floor(percent)))}%`} height="100%" backgroundColor="claude" />
        </Box>
        <Text tabular>{`${Math.floor(percent)}%`}</Text>
      </Box>
    )

    return (
      <Box flexDirection="column" gap="sm" width="100%">
        {handoff && (
          <Box flexDirection="column">
            <Text bold color="claude">{`Handoff ready. Open a new chat in ${handoff.folder} and paste:`}</Text>
            <Text mono wrap="wrap">{handoff.text}</Text>
          </Box>
        )}
        <Box flexWrap="wrap" columnGap="md" alignItems="center">
          {context !== null && meter('Context', context)}
          {limits.map(l => meter(NAMES[l.kind] ?? l.kind, l.percent))}
          <Button key="copy" label="Copy handoff" onPress={() => copyHandoff($, e.surface)} />
          {handoff && <Button key="hide" label="Hide" onPress={() => update($, extra, old => ({ ...old, handoff: null }))} />}
        </Box>
      </Box>
    )
  })
}
