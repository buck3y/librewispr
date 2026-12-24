// LibreWispr's mark in the footer of OpenCode. Written by `librewispr connect`, taken away by `librewispr disconnect`.
import { readFileSync } from "node:fs"
import { Plugin } from "@opencode/plugin/tui"
import { Show, createSignal } from "solid-js"

/** What to show: the mark while the app is ready, bars as high as those in its pill while it listens. Nothing when it isn't running. */
function read(): string {
  try {
    const [first, , bars] = readFileSync("@STATE@", "utf8").split("\n")
    const [pid, ...rest] = first.split(" ")
    process.kill(Number(pid), 0)
    const word = rest.join(" ")
    return word === "ready" ? "@MARK@" : /^[▁-█]+$/.test(bars ?? "") ? bars : `@MARK@ ${word}`
  } catch {
    return ""
  }
}

export default Plugin.define({
  id: "sotto.mark",
  setup(context) {
    const [shown, setShown] = createSignal(read())
    const timer = setInterval(() => setShown(read()), 120)
    const Mark = () => (
      <Show when={shown()}>
        <text fg={shown() === "@MARK@" ? context.theme.text.muted : (context.theme.text.feedback.info?.base ?? context.theme.text.base)}>{shown()}</text>
      </Show>
    )
    const leave = context.ui.slot({ append: "prompt.footer.status", render: () => <Mark /> })
    return () => {
      clearInterval(timer)
      leave()
    }
  },
})
