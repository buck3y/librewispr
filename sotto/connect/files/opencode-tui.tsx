// Sotto's mark in the footer of OpenCode. Written by `sotto connect`, taken away by `sotto disconnect`.
import { readFileSync } from "node:fs"
import { Plugin } from "@opencode/plugin/tui"
import { Show, createSignal } from "solid-js"

/** What the app is doing: ready, listening or tidying up. Nothing when it isn't running. */
function read(): string {
  try {
    const [pid, ...rest] = readFileSync("@STATE@", "utf8").trim().split(" ")
    process.kill(Number(pid), 0)
    return rest.join(" ")
  } catch {
    return ""
  }
}

export default Plugin.define({
  id: "sotto.mark",
  setup(context) {
    const [word, setWord] = createSignal(read())
    const timer = setInterval(() => setWord(read()), 250)
    const Mark = () => (
      <Show when={word()}>
        <text fg={word() === "ready" ? context.theme.text.muted : context.theme.text.accent}>
          {word() === "ready" ? "@MARK@" : `@MARK@ ${word()}`}
        </text>
      </Show>
    )
    const places = (["home.footer.status", "prompt.footer.status"] as const).map((append) => context.ui.slot({ append, render: () => <Mark /> }))
    return () => {
      clearInterval(timer)
      places.forEach((leave) => leave())
    }
  },
})
