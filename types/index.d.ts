export type Limit = { kind: string; percent: number }
export type Handoff = { text: string; folder: string }
export type Reading = { context: number | null; limits: Limit[] }
export type Extra = { recall: boolean; resets: Record<string, string>; handoff: Handoff | null }

declare module 'claude-code' {
  interface PluginState {
    'session-health': { reading: Shaped<Reading>; extra: Shaped<Extra> }
  }
}
