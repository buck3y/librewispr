// LibreWispr's pill in Claude Code, in the middle under the prompt. Written by `librewispr connect`, taken away by `librewispr disconnect`.
// LibreWispr keeps a small file with what it is doing and how loud it is. This reads that file and draws the pill. It starts nothing and sends nothing.
const FILE = '@STATE@'
const BLOCKS = ' ▁▂▃▄▅▆▇█'
const N = 13 // bars, as in the app: low voices in the middle, consonants at the edges
const [DARK, CREAM, GOLD, REST] = [[22, 22, 20], [253, 252, 240], [255, 219, 128], [120, 119, 112]]

let word = '' // ready, listening, tidying up, or nothing when it isn't running
let want = [] // how high each bar should be, 0 to 1. Nothing: it isn't hearing yet
let now = Array(N).fill(0) // and how high it is drawn
let open = 0 // 0: at rest, a thin line. 1: the whole pill
let light = 0 // where the light is that runs along the dots
let seen = 0 // when the file last changed
let age = 0 // for how many looks it hasn't
let tick = 0
let busy = false
let round = false // this terminal draws all block characters itself, exactly to the edges of a cell

const mix = (c, a) => '#' + c.map((v, i) => Math.round(v * a + DARK[i] * (1 - a)).toString(16).padStart(2, '0')).join('')
const PILL = mix(DARK, 1)

async function look($) {
  if (busy) return
  busy = true
  try { await step($) } finally { busy = false }
}

async function step($) {
  tick += 1
  if ((word === '' || (word === 'ready' && open === 0)) && tick % 2) return // at rest, five times a second is enough
  const was = `${word} ${open}`
  try {
    const { mtimeMs } = await $.fs.stat(FILE)
    if (mtimeMs !== seen) {
      const [first, , third = ''] = (await $.fs.read(FILE)).split('\n')
      const said = first.replace(/^\d+ /, '')
      word = ['ready', 'listening', 'tidying up'].includes(said) ? said : ''
      const bars = [...third.trim()].map(c => BLOCKS.indexOf(c))
      want = bars.length === N && bars.every(b => b > 0) ? bars.map(b => (b - 1) / 7) : []
      age = seen ? 0 : ((await $.clock.now()) - mtimeMs) / 100
      seen = mtimeMs
    } else age += tick % 2 ? 1 : 2
    // LibreWispr touches the file every 30 seconds, and takes it away when it closes. An old one means that it crashed.
    if (age > 1000) word = ''
  } catch {
    word = ''
    seen = 0
  }
  const active = word === 'listening' || word === 'tidying up'
  open = active ? Math.min(1, open + 0.5) : Math.max(0, open - 0.5)
  now = now.map((v, i) => { // up at once, down softly
    const to = word === 'listening' ? want[i] ?? 0 : 0
    return Math.abs(to - v) < 0.03 ? to : v + (to - v) * (to > v ? 0.85 : 0.45)
  })
  light = ((await $.clock.now()) / 1100) * 2 * Math.PI
  if (active || was !== `${word} ${open}`) $.ui.invalidate('ui.render')
}

// The pill as rows of [text, its colour, what is behind it].
function drawn(rows, columns) {
  if (!open) return rows > 1 ? [[['▁▁▁▁', mix(REST, 1)]], [['▔▔▔▔', mix(REST, 1)]]] : [[['━━━━', mix(REST, 1)]]]
  const from = open < 1 ? 4 : columns < 64 ? 2 : 0 // half open, or in a narrow terminal, it has fewer bars
  const heard = want.length > 0
  const cells = now.slice(from, N - from).map((v, k) => {
    const i = k + from
    if (word === 'tidying up') return [0, mix(GOLD, 0.34 + 0.66 * Math.max(0, Math.cos(light - i * 0.4)))]
    return [v, mix(CREAM, word === 'listening' && !heard ? 0.34 : 1)]
  })
  const row = (left, right, bar) => [
    ...left, [' ', PILL, PILL],
    ...cells.flatMap(([v, colour], k) => [...(k ? [[' ', PILL, PILL]] : []), bar(1 + Math.round(v * 7), colour)]),
    [' ', PILL, PILL], ...right,
  ]
  if (rows < 2) return [row([['▐', PILL]], [['▌', PILL]], (n, c) => [BLOCKS[n], c, PILL])]
  const [a, b, c, d] = round ? ['▄▇', '▇▄', '▀🮆', '🮆▀'] : ['▄', '▄', '▀', '▀'] // its round ends
  // Each bar grows up from the middle in the upper row, and down from it in the lower one: there, what is drawn is the rest of the cell.
  return [row([[a, PILL]], [[b, PILL]], (n, colour) => [BLOCKS[n], colour, PILL]), row([[c, PILL]], [[d, PILL]], (n, colour) => n > 7 ? ['█', colour, PILL] : [BLOCKS[8 - n], PILL, colour])]
}

export function register(on) {
  on('session.start', async ($, e, next) => {
    try { round = ['ghostty', 'WezTerm', 'kitty'].includes(await $.env.get('TERM_PROGRAM')) } catch {}
    $.clock.every(100, () => look($))
    return next(e)
  })
  on('ui.render', { component: 'StatusLine' }, async ($, e, next) => {
    if (!word) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const { columns, maxRows, text } = e.props
    const rows = drawn(maxRows, columns)
    const wide = rows[0].reduce((n, [t]) => n + [...t].length, 0)
    const left = Math.max(0, Math.round((columns - wide) / 2))
    const pill = h(Box, { flexDirection: 'column', flexShrink: 0 }, ...rows.map(r => h(Text, null, ...r.map(([t, color, backgroundColor]) => h(Text, { color, backgroundColor }, t)))))
    const own = text ? await next(e) : null // the user's own status line: beside the pill if it is short enough, else above it
    const long = own ? Math.max(...text.split('\n').map(l => l.replace(/\x1b(\[[\d;:]*m|\]8;[^\x07\x1b]*(\x07|\x1b\\))/g, '').length)) : 0
    const most = columns < 64 ? 23 : 31 // the open pill: whether there is room beside it must not change when it opens
    if (long > (columns - most) / 2 - 2) return h(Box, { flexDirection: 'column' }, own, h(Box, { paddingLeft: left }, pill))
    return h(Box, { flexDirection: 'row' }, own, h(Box, { marginLeft: left - long, flexShrink: 0 }, pill)) // the engine's own node may not stand in a box with a width
  })
}
