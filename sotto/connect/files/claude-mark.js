// Sotto's mark in the status line of Claude Code, after your own if you have one. Written by `sotto connect`, taken away by `sotto disconnect`.
// The app keeps one word in a small file: ready, listening or tidying up. This only reads that file. It starts nothing and sends nothing.
const FILE = '@STATE@'
let mark = ''

async function look($) {
  let now = ''
  try {
    const { mtimeMs } = await $.fs.stat(FILE)
    // Sotto touches the file every 30 seconds, and takes it away when it closes. An old one means that it crashed.
    if ((await $.clock.now()) - mtimeMs < 100_000) {
      const word = (await $.fs.read(FILE)).split('\n')[0].replace(/^\d+ /, '')
      if (word === 'ready') now = '\x1b[2m@MARK@\x1b[22m'
      else if (word === 'listening' || word === 'tidying up') now = `\x1b[35m@MARK@ ${word}\x1b[39m`
    }
  } catch {}
  if (now === mark) return
  mark = now
  $.ui.invalidate('ui.render')
}

export function register(on) {
  on('session.start', async ($, e, next) => {
    $.clock.every(400, () => look($))
    return next(e)
  })
  on('ui.render', { component: 'StatusLine' }, async ($, e, next) => {
    if (!mark) return next(e)
    const { text } = e.props
    return next({ ...e, props: { ...e.props, text: text ? `${text.trimEnd()}  ${mark}` : mark } })
  })
}
