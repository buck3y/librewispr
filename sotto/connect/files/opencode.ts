// LibreWispr for OpenCode: its tools, /sotto-recap, and which project a session is in. Written by `librewispr connect`, taken away by `librewispr disconnect`.
import { execFile, spawn } from "node:child_process"
import { Plugin } from "@opencode/plugin"

const SOTTO = @LAUNCHER@
const EVENTS = {
  "session.created": "SessionStart",
  "session.execution.started": "UserPromptSubmit",
  "session.execution.succeeded": "Stop",
  "permission.asked": "PermissionRequest",
  "form.created": "Question",
} as const

/** Tell LibreWispr what is going on. Never waits for it, and never complains. */
function tell(event: string, id: string, cwd: string) {
  try {
    const child = spawn(SOTTO, ["hook", "opencode"], { stdio: ["pipe", "ignore", "ignore"], windowsHide: true })
    child.on("error", () => {})
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify({ hook_event_name: event, session_id: id, cwd }))
    child.unref()
  } catch {}
}

function recap(back: string, cwd: string): Promise<string> {
  return new Promise((done) => {
    execFile(SOTTO, ["recap", ...(/^\d+$/.test(back) ? [back] : [])], { cwd, timeout: 10_000 }, (error, out, said) =>
      done(error || !out.trim() ? `Tell me this, and nothing else: ${said.trim() || "LibreWispr isn't running"}` : out.trim()),
    )
  })
}

export default Plugin.define({
  id: "sotto",
  async setup(ctx) {
    const { directory } = ctx.location
    await ctx.mcp.transform((editor) => {
      if (!editor.get("sotto")) editor.set("sotto", { type: "local", command: [SOTTO, "mcp"], timeout: { execution: 600_000 } })
    })
    await ctx.command.transform((editor) => {
      editor.add({
        name: "sotto-recap",
        description: "Go on where you left off, from what you said with LibreWispr",
        execute: async ({ sessionID, prompt, delivery }) => {
          await ctx.session.prompt({ ...prompt, sessionID, text: await recap(prompt.text.trim(), directory), delivery })
        },
      })
    })
    const closed = new AbortController()
    void (async () => {
      const types = Object.keys(EVENTS) as (keyof typeof EVENTS)[]
      for await (const event of ctx.event.subscribe({ types, signal: closed.signal })) {
        const about = event.data as { sessionID?: string }
        tell(EVENTS[event.type as keyof typeof EVENTS], about?.sessionID ?? "", directory)
      }
    })().catch(() => {})
    tell("SessionStart", "", directory)
    return () => closed.abort()
  },
})
