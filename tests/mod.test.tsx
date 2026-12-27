import { expect, test } from 'claude-code/testing'

const RESET = '2030-01-01T00:00:00.000Z'
const REPLY = JSON.stringify({ recall: true, resets: { five_hour: '14:30' }, handoff: null })
const reading = (tokens: number, five = 10, week = 10) => ({
  context: { tokens, window: 1_000_000 },
  rateLimits: [
    { kind: 'five_hour', percentUsed: five, resetsAt: RESET },
    { kind: 'seven_day', percentUsed: week, resetsAt: RESET },
  ],
  changed: ['context' as const],
})

test('starts the script on the first reading, then only when a level could be crossed', async ($, on) => {
  const sent: any[] = []
  let exitCode = 0
  const toasts: string[] = []
  on('session.measure', (_, e) => ({ changed: e.changed }))
  on('session.id', () => ({ value: 's1' }))
  on('session.root', () => ({ value: '/tmp/p' }))
  on('session.info', () => ({ value: { transcriptPath: '/tmp/t.jsonl' } }) as any)
  on('ui.toast', (_, e: any) => { toasts.push(JSON.stringify(e)); return { value: undefined } as any })
  on('process.run', (_, e: any) => {
    sent.push(JSON.parse(e.stdin ?? e.init?.stdin))
    return { value: { exitCode, stdout: REPLY, stderr: 'boom', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.measure(reading(10_000))
  expect(sent.length).toBe(1)
  await $.session.measure(reading(500_000, 49, 49))
  expect(sent.length).toBe(1)
  await $.session.measure(reading(800_000))
  expect(sent.length).toBe(2)
  expect(sent[1].context_window).toEqual({ total_input_tokens: 800_000, context_window_size: 1_000_000 })
  expect(sent[1].transcript_path).toBe('/tmp/t.jsonl')
  await $.session.measure(reading(801_000))
  expect(sent.length).toBe(2)
  await $.session.measure(reading(801_000, 50))
  expect(sent.length).toBe(3)
  await $.session.measure(reading(801_000, 50, 60))
  expect(sent.length).toBe(4)
  exitCode = 1
  await $.session.measure(reading(850_000, 50, 60))
  expect(toasts.length).toBe(1)
  exitCode = 0
  await $.session.measure(reading(850_000, 50, 60))
  expect(sent.length).toBe(6)
})

const stubs = (on: any, reply: () => string) => {
  const seen = { asked: [] as any[], copied: [] as string[], toasts: [] as string[] }
  on('session.measure', (_: any, e: any) => ({ changed: e.changed }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 's1' }))
  on('session.root', () => ({ value: '/tmp/p' }))
  on('session.info', () => ({ value: { transcriptPath: '/tmp/t.jsonl' } }))
  on('session.usage', () => ({ value: { startedAt: 0, ...reading(330_000, 4, 48) } }))
  on('ui.copy', (_: any, e: any) => { seen.copied.push(e.text); return { value: { isCopied: true } } })
  on('ui.toast', (_: any, e: any) => { seen.toasts.push(JSON.stringify(e)); return { value: undefined } })
  on('process.run', (_: any, e: any) => {
    seen.asked.push(JSON.parse(e.init.stdin))
    return { value: { exitCode: 0, stdout: reply(), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  return seen
}

const BAND = { plugin: 'session-health', component: 'AbovePrompt', props: { hasSurvey: false } } as const

test('orange bars show by the message box on every surface', async ($, on) => {
  stubs(on, () => REPLY)
  await $.session.measure(reading(330_000, 4, 48))
  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface } as any)
    for (const words of [/^Context$/, /^33%$/, /^5-hour limit$/, /^4%$/, /^Week$/, /^48%$/]) expect((await ui.find({ type: 'Text', text: words })) !== undefined).toBe(true)
    const bars = (await ui.findAll({ type: 'Box' })).filter((b: any) => b.props.backgroundColor === 'claude')
    expect(bars.map((b: any) => b.props.width)).toEqual(['33%', '4%', '48%'])
    expect(await ui.find({ type: 'Text', text: /Handoff ready/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('at 80% the handoff shows by the message box, and Hide puts it away', async ($, on) => {
  stubs(on, () => JSON.stringify({ recall: true, resets: {}, handoff: { text: '/recall:session s1', folder: '/tmp/p' } }))
  await $.session.measure(reading(800_000))
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' } as any)
  expect((await ui.find({ type: 'Text', text: /recall:session s1/ })) !== undefined).toBe(true)
  await ui.press({ key: 'hide' })
  expect(await ui.find({ type: 'Text', text: /recall:session s1/ })).toBeUndefined()
  await ui.unmount()
})

test('Copy handoff by the message box makes, copies and shows it', async ($, on) => {
  const seen = stubs(on, () => JSON.stringify({ recall: true, resets: {}, handoff: { text: '/recall:session s1', folder: '/tmp/p' } }))
  await $.session.measure(reading(10_000))
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' } as any)
  await ui.press({ key: 'copy' })
  expect(seen.asked.at(-1).handoff).toBe(true)
  expect(seen.copied).toEqual(['/recall:session s1'])
  await ui.unmount()
})
