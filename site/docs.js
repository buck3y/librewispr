// Copy buttons, and a search that happens on this page alone.
(() => {
  for (const pre of document.querySelectorAll(".text pre")) {
    const b = Object.assign(document.createElement("button"), { className: "copy", type: "button", textContent: "Copy" })
    b.onclick = async () => { await navigator.clipboard.writeText(pre.querySelector("code").textContent.trim()); b.textContent = "Copied"; setTimeout(() => b.textContent = "Copy", 1500) }
    pre.append(b)
  }
  const box = document.querySelector(".search input"), list = document.querySelector(".search ol"), menu = document.querySelector(".menu details")
  if (matchMedia("(min-width: 901px)").matches) menu.open = true
  const all = () => window.sections || new Promise(done => document.head.append(Object.assign(document.createElement("script"), { src: "search.js", onload: () => done(window.sections) })))
  const plain = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
  function snippet(text, words) {
    const low = plain(text), at = Math.max(0, Math.min(...words.map(w => low.indexOf(w)).filter(i => i >= 0), text.length)), from = Math.max(0, text.lastIndexOf(" ", Math.max(0, at - 30)))
    const out = document.createElement("span"), piece = (from ? "…" : "") + text.slice(from, from + 110).trim() + (text.length > from + 110 ? "…" : "")
    piece.split(new RegExp(`(${words.map(w => w.replace(/[^\p{L}\p{N}]/gu, "\\$&")).join("|")})`, "iu")).forEach((p, i) => out.append(i % 2 ? Object.assign(document.createElement("mark"), { textContent: p }) : p))
    return out
  }
  async function look() {
    const words = plain(box.value).split(/\s+/).filter(w => w.length > 1)
    const found = !words.length ? [] : (await all()).map(s => {
      const title = plain(s.title), of = plain(s.of), text = plain(s.text)
      const score = words.map(w => title.includes(w) ? 5 : of.includes(w) ? 3 : text.includes(w) ? 1 : 0)
      return [score.includes(0) ? 0 : score.reduce((a, b) => a + b), s]
    }).filter(f => f[0]).sort((a, b) => b[0] - a[0]).slice(0, 7)
    list.replaceChildren(...found.map(([, s]) => {
      const li = document.createElement("li"), a = Object.assign(document.createElement("a"), { href: `${s.page}.html${s.at ? "#" + s.at : ""}` })
      a.append(Object.assign(document.createElement("b"), { textContent: s.at ? `${s.of}: ${s.title}` : s.title }), snippet(s.text, words))
      li.append(a); return li
    }))
    if (words.length && !found.length) list.replaceChildren(Object.assign(document.createElement("li"), { textContent: "Nothing found. Try another word." }))
  }
  box.addEventListener("input", look)
  addEventListener("keydown", e => { if (e.key === "/" && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); box.focus() } if (e.key === "Escape" && document.activeElement === box) { box.value = ""; look() } })
})()
