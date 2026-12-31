// Kinsmith, AGPL-3.0-only with an additional permission: see LICENSE and ADDITIONAL-PERMISSION.md at https://github.com/ESoch/kinsmith
'use strict'
// The timeline: a row for each life, a year that is moved along them, who was alive in it and what happened, and the same
// as a list. How this file hangs in the page is said in app.js. `first` and `last` of an event are the earliest and
// latest year that the record's words can mean, and null where they set no limit.
;(window.VIEWS = window.VIEWS || {}).timeline = kit => {
  const { el, svg, count, day, data, person, claim, sideName, nameOf, yearsText, quarter, badge } = kit
  const { personLink, proofLink, go, redraw, piece, EVENT } = kit

  const ENDS = ['birth', 'baptism', 'death', 'burial']  // where a bar begins and ends, so no dot of their own
  const DID = {
    birth: 'was born', baptism: 'was baptised', marriage: 'married', death: 'died', burial: 'was buried',
    residence: 'was living', migration: 'moved', occupation: 'was working', military: 'was serving', other: 'is named',
  }
  const TOLD = Object.keys(DID)  // what is told first of one year
  const WITH = { birth: 'baptism', death: 'burial' }  // told in one sentence when both fall in one year
  const ROWS = 20, FEW = 5  // how many lives a side shows before it is opened, in the picture and on a phone

  let chosen = null, picked = null, wordy = false, arriving = false, leaving = null, built = null, family = null
  const opened = new Set()

  // What happened

  const events = () => data().events || []
  const from = e => e.first ?? e.last
  const to = e => e.last ?? e.first
  const at = e => Math.floor((from(e) + to(e)) / 2)  // the year a step or a press leads to
  const covers = (e, year) => from(e) <= year && year <= to(e)
  const byTime = (a, b) => from(a) - from(b) || to(a) - to(b)
  const inLife = (a, b) => at(a) - at(b) || ENDS.indexOf(a.what) - ENDS.indexOf(b.what)
  const side = e => e.branch || 0
  const SIDES = [1, 2, 3, 4, 0]
  const laneName = n => n ? `${sideName(n)} side` : 'Nearest family'
  const stops = () => [...new Set(events().map(at))].sort((a, b) => a - b)

  // Lives

  // One life, as `spans` of the page data has it: the years it may have run over (`from`, `to`), those in which the case
  // shows them alive (`sure`), the part of these that settled records show (`firm`), and which ends no record sets.
  function life({ person: id, alive, settled, first, last, open, sure, children }, did) {
    const now = +data().built.slice(0, 4), years = pair => pair && [pair[0], pair[1] ?? now]
    const one = (...kinds) => kinds.map(kind => did.find(e => e.what === kind)).find(Boolean)
    return {
      id, did, side: person(id).branch || 0, born: one('birth', 'baptism'), sure: years(alive), firm: years(settled),
      from: first, to: last ?? now, openStart: open[0], openEnd: open[1], settled: sure,
      children: events().filter(e => children.includes(e.id)),
    }
  }

  const alive = (one, year) => Boolean(one.sure) && one.sure[0] <= year && year <= one.sure[1]
  const firm = (one, year) => Boolean(one.firm) && one.firm[0] <= year && year <= one.firm[1]
  // Whether anything settled dates this life. A settled link alone dates nobody.
  const dated = one => [...one.did, ...one.children].some(e => e.sure)
  const perhaps = (one, year) => !alive(one, year) && one.from <= year && year <= one.to
  const start = one => one.born ? at(one.born) : one.sure ? one.sure[0] : one.from

  // Everybody in the family with something dated, and the scale they stand on. Worked out once for each state of the case.
  function known() {
    if (built === data()) return family
    built = data()
    const did = new Map(data().spans.map(span => [span.person, []])), line = new Map()
    for (const e of events()) for (const id of e.people) did.get(id)?.push(e)
    for (const x of data().lines) line.set(x.person, Math.min(x.generation, line.get(x.person) ?? x.generation))
    const lives = data().spans.map(span => life(span, did.get(span.person))).sort((a, b) => start(a) - start(b) || a.to - b.to)
    // At once the picture shows the direct line, where two dates make a stretch of life, and the nearest first when
    // there are many. Everybody else is one line under their side.
    for (const n of SIDES) {
      lives.filter(one => one.side === n && line.has(one.id) && (!n || (one.sure && one.sure[0] < one.sure[1])))
        .sort((a, b) => line.get(a.id) - line.get(b.id)).slice(0, ROWS).forEach(one => { one.shown = true })
    }
    const first = Math.min(...lives.map(one => one.from), ...events().map(from))
    const last = Math.max(...lives.map(one => one.to), ...events().map(to))
    const room = Math.max(4, (last - first) / 30)  // for what fades out beyond the first and the last date
    const low = Math.floor((first - room) / 10) * 10, high = Math.ceil(last + room)
    // How many of these stretches cover each year.
    const numbers = some => {
      const change = new Map()
      for (const [since, until] of some.filter(Boolean)) {
        change.set(since, (change.get(since) || 0) + 1)
        change.set(until + 1, (change.get(until + 1) || 0) - 1)
      }
      let now = 0
      return Array.from({ length: high - low + 1 }, (_, i) => { now += change.get(low + i) || 0; return now })
    }
    family = { lives, low, high, first, last, numbers, x: year => (year - low) / (high - low) * 100 }
    return family
  }

  const lives = () => known().lives
  const within = year => Math.min(known().last, Math.max(known().first, year))

  // Where the page opens: near the present, in the last year in which nearly as many were alive as ever. The settled lives
  // come first: old trees can put many more people into a century that no record has reached yet.
  function opening() {
    const { low, numbers } = known(), settled = lives().some(one => one.firm)
    const many = numbers(lives().map(one => settled ? one.firm : one.sure))
    const most = Math.max(...many)
    return most ? low + many.findLastIndex(n => n >= most * 0.8) : stops()[0]
  }

  const pick = year => go(`#/timeline/${year}`, { instead: true })
  const press = id => {
    picked = picked === id ? null : id
    redraw()
  }

  // In words

  const unseen = words => el('span', { class: 'timeline-sr' }, words)
  // The tone of a sign says it to the eye. This says it to a screen reader.
  const unsaid = settled => settled ? null : unseen(' Not settled.')
  const sign = settled => el('span', { class: `timeline-sign${settled ? '' : ' unsure'}`, 'aria-hidden': 'true' })

  const MONTH = /^(?:(\d{1,2}) )?((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*) (\d{4})$/
  const WHOLE = 'JanFebMarAprMayJunJulAugSepOctNovDec'

  // When, as exact as the record's words and no more. In a list of one year that year is not said again.
  function when(e, year) {
    const words = day(e.date), [, date, month] = MONTH.exec(words) || []
    if (e.first === year && e.last === year && words === String(year)) return ''
    if (e.first === year && e.last === year && month) return date ? ` on ${date} ${month}` : ` in ${month}`
    if (month) return date ? ` on ${words}` : ` in ${words}`
    if (/^\d{4}( or \d{4})?$/.test(words)) return ` in ${words}`
    return /^(about|around|before|after|between|by|from|since|until|early|late)\b/i.test(words)
      ? ` ${words[0].toLowerCase()}${words.slice(1)}` : ` (${words})`
  }

  // Where, without the country, which nearly every line would repeat.
  function where(e, before) {
    if (!e.place) return ''
    if (before && before.place === e.place) return ' there'
    const place = e.place.split(', ').slice(0, 2).join(', ')
    if (e.what === 'migration') return `; the record names ${place}`
    if (/^(near|at|in|on|off|by)\b/i.test(place)) return ` ${place}`
    return /\d|\b(street|road|lane|house|farm|hall|mill|church|churchyard|cemetery|hospital)\b/i.test(place)
      ? ` at ${place}` : ` in ${place}`
  }

  // How old they were when they died: to the year where both days are known, and else about.
  function aged({ born }, e) {
    const known = born && [born.first, born.last, e.first, e.last].every(Number.isFinite)
    if (!known || born.last - born.first + e.last - e.first > 10) return ''
    const [b, d] = [born, e].map(x => MONTH.exec(day(x.date))).map(m => m && m[1] && [+m[3], WHOLE.indexOf(m[2].slice(0, 3)), +m[1]])
    if (born.what === 'birth' && b && d) {
      const old = d[0] - b[0] - (d[1] < b[1] || (d[1] === b[1] && d[2] < b[2]) ? 1 : 0)
      return old > 0 ? `, aged ${old}` : ''
    }
    const old = at(e) - at(born)
    return old > 0 ? `, aged about ${old}` : ''
  }

  // What somebody did, which leads to its proof.
  function deed(e, key, { year, before, bare } = {}) {
    const one = e.what === 'death' && lives().find(found => found.id === e.people[0])
    const words = `${bare || DID[e.what]}${when(e, year)}${where(e, before)}${one ? aged(one, e) : ''}`
    const proof = e.claim && claim(e.claim)
    return proof ? el('a', { class: 'timeline-proof', href: `#/proof/${proof.id}`, 'data-key': `${key}-proof-${e.id}` },
      words, unseen(', see the proof')) : words
  }

  // A note is told in its own words, and with its date only where that says more than the year that is shown.
  function note(e, key, year) {
    const words = `${e.summary.replace(/\.\s*$/, '')}${e.first === year && e.last === year ? '' : ` (${day(e.date)})`}`
    const proof = e.claim && claim(e.claim)
    return proof ? el('a', { class: 'timeline-proof', href: `#/proof/${proof.id}`, 'data-key': `${key}-proof-${e.id}` },
      words, unseen(', see the proof')) : words
  }

  // The sentences of a year: what surely happened in it first, and births before deaths. Notes come last.
  function sentences(year) {
    const exact = e => e.first === year && e.last === year
    const found = events().filter(e => covers(e, year)).sort((a, b) =>
      (a.what === 'other') - (b.what === 'other') || exact(b) - exact(a) || TOLD.indexOf(a.what) - TOLD.indexOf(b.what) || side(a) - side(b))
    const second = e => WITH[e.what] && exact(e) &&
      found.find(x => x.what === WITH[e.what] && exact(x) && x.people[0] === e.people[0])
    const joined = new Set(found.map(second).filter(Boolean))
    return found.filter(e => !joined.has(e)).map(e => {
      if (e.what === 'other') return [el('span', { 'data-event': e.id }, note(e, 'year', year)), '. ', unsaid(e.sure)]
      const next = second(e)
      return [
        el('span', { 'data-event': e.id },
          e.people.map((id, i) => [i ? ' and ' : null, personLink(id, `year-${e.id}-${id}`)]), ' ', deed(e, 'year', { year })),
        next ? [' and ', el('span', { 'data-event': next.id }, deed(next, 'year', { year, before: e }))] : null,
        '. ', unsaid(e.sure),
      ]
    })
  }

  function panel() {
    const here = lives().filter(one => alive(one, chosen)), may = lives().filter(one => perhaps(one, chosen)).length
    const settled = here.filter(one => firm(one, chosen)).length, all = sentences(chosen), first = wordy ? all : all.slice(0, 2)
    const counted = () => `${settled || 'None'} of these ${here.length} ${settled > 1 ? 'are' : 'is'} settled. `
    const facts = [
      !here.length || settled === here.length ? '' : here.length === 1 ? 'That one is not settled. ' : counted(),
      may ? `${may} more may have been alive. ` : '',
    ].join('')
    const more = all.length > 2 ? el('button', {
      type: 'button', class: 'timeline-more', 'data-key': 'timeline-rest', 'aria-expanded': String(wordy),
      on: { click: () => { wordy = !wordy; redraw() } },
    }, wordy ? 'Show fewer' : [`And ${all.length - 2} more`, unseen(' of this year')]) : null
    return [
      el('h2', { id: 'timeline-shown' }, here.length ? `In ${chosen}, ${here.length} of the family ${here.length === 1 ? 'was' : 'were'} alive.`
        : `In ${chosen}, nobody in the family is known to have been alive.`),
      wordy ? el('ul', { class: 'timeline-told' }, first.map(words => el('li', {}, words))) : null,
      el('div', { class: 'timeline-facts' },
        el('p', {}, wordy ? null : first, all.length ? null : 'No event is dated to this year. ', more),
        facts ? el('p', { class: 'timeline-quiet' }, facts) : null),
    ]
  }

  // Their age in this year: "64", "about 43", or a word where no birth sets it.
  function age(one) {
    const word = words => el('small', {}, words)
    if (perhaps(one, chosen)) return [word('perhaps')]
    if (!alive(one, chosen)) return []
    const { born } = one, old = born && chosen - at(born)
    // Past 110 only a death or a burial makes an age of it. A later dated fact alone is more likely wrong, or somebody else's.
    const ended = () => one.did.some(e => e.what === 'death' || e.what === 'burial')
    if (!born || born.first === null || born.last === null || born.last - born.first > 10 || old < 0 || (old > 110 && !ended())) {
      return [word('alive')]
    }
    if (!old) return [word('born')]
    // A baptism can be long after the birth, so an age counted from one is never exact.
    return [unseen('aged '), born.what === 'birth' && born.first === born.last ? null : word('about '), String(old)]
  }

  // The picture

  const set = (node, values) => {
    for (const [name, value] of Object.entries(values)) node.style.setProperty(name, value)
    return node
  }

  // A bar is solid over the years in which they were certainly alive, and lighter where only something unsettled says so.
  // It fades out over the years a rough date leaves open, or a little way where no record sets that end.
  function bar(one) {
    const { x } = known(), middle = (one.from + one.to) / 2, [since, until] = one.sure || [middle, middle]
    const [start, end] = one.firm || [until, since], tone = settled => settled ? '' : ' doubt'
    const place = (name, near, far, settled) => set(el('span', { class: name + tone(settled) }),
      { '--from': `${x(near)}%`, '--wide': `${Math.abs(x(far) - x(near))}%` })
    const fade = (way, open, near, far, settled) => !open && near === far ? null
      : place(`timeline-fade ${way}${open ? ' open' : ''}`, near, far, settled)
    // No year at all may be certain. Then the two fades meet, in the tone of what there is.
    const before = fade('before', one.openStart, since, one.from, one.sure ? start === since && one.firm : dated(one))
    const after = fade('after', one.openEnd, until, one.to, one.sure ? end === until && one.firm : dated(one))
    const parts = !one.sure ? [] : !one.firm ? [[since, until, false]]
      : [[since, start, false], [start, end, true], [end, until, false]].filter(([a, b, settled]) => settled || a < b)
    return [before, parts.map(([a, b, settled], i) => place(
      `timeline-solid${before || i ? ' on-from' : ''}${after || i < parts.length - 1 ? ' on-to' : ''}`, a, b, settled)), after]
  }

  // Only the life that is pressed shows what happened in it: a dot for each event, as long as its date is rough.
  const dots = one => [...one.did.filter(e => !ENDS.includes(e.what)), ...one.children].map(e =>
    set(el('span', { class: 'timeline-dot', 'data-mark': e.id }), { '--from': `${known().x(from(e))}%`, '--wide': `${known().x(to(e)) - known().x(from(e))}%` }))

  function detail(one) {
    const say = e => {
      if (e.what === 'other') return el('li', { 'data-event': e.id }, note(e, 'life'))
      const others = e.what === 'marriage' ? e.people.filter(id => id !== one.id) : []
      const bare = one.children.includes(e) ? `Birth of ${nameOf(e.people[0])}` : [EVENT[e.what], ...others.map(nameOf)].join(' ')
      return el('li', { 'data-event': e.id }, deed(e, 'life', { bare }))
    }
    return el('div', { class: 'timeline-detail' },
      el('ul', {}, [...one.did, ...one.children].sort(inLife).map(say)),
      el('p', {}, one.settled ? null : 'This link is not settled yet. ',
        el('a', { href: `#/person/${one.id}`, 'data-key': `open-${one.id}` }, 'Open this person', unseen(`, ${nameOf(one.id)}`))))
  }

  function row(one) {
    const now = one.id === picked
    return el('li', {
      class: `timeline-life${one.settled ? '' : ' unsure'}${one.shown ? '' : ' folded'}${now ? ' pressed' : ''}`, 'data-life': one.id,
    },
    el('button', {
      type: 'button', class: 'timeline-who', 'data-key': `life-${one.id}`, 'aria-expanded': String(now), on: { click: () => press(one.id) },
    }, nameOf(one.id), unseen(`, ${yearsText(person(one.id)) || 'no birth or death dated'}.${one.settled ? '' : ' Not settled.'}`)),
    el('span', { class: 'timeline-age' }), sign(one.settled),
    el('span', { class: 'timeline-track', 'aria-hidden': 'true' }, bar(one), now ? dots(one) : null),
    now ? detail(one) : null)
  }

  // A side: its rows, and one line for those who are folded away. On a phone other rows are folded, so it has two lines.
  function lane(n) {
    const here = lives().filter(one => one.side === n)
    if (!here.length) return null
    const open = opened.has(n), folded = here.filter(one => !one.shown).length
    const fold = (kind, words) => el('button', {
      type: 'button', class: `timeline-more timeline-${kind}`, 'data-key': `timeline-${kind}-${n}`, 'aria-expanded': String(open),
      on: { click: () => { opened[open ? 'delete' : 'add'](n); redraw() } },
    }, open ? 'Show fewer' : words)
    return el('section', { class: `timeline-lane${open ? ' open' : ''}`, 'data-branch': n },
      el('h3', {}, n ? quarter(n) : null, laneName(n)),
      el('ul', {}, here.map(row)),
      folded ? el('p', { class: 'timeline-fold timeline-wide' },
        fold('folded', folded < here.length ? `and ${folded} more` : count(folded, 'person', 'people')), el('span', { class: 'timeline-also' })) : null,
      el('p', { class: 'timeline-fold timeline-narrow' }, fold('over', '')))
  }

  // How many were alive in each year, as a hill over the same years as the rows: as high at a year as its sentence says,
  // and the settled in front of the others. It is for the eye and the hand. The year under it says the same in words.
  function hill() {
    const { numbers, high, low } = known(), all = numbers(lives().map(one => one.sure))
    const top = Math.max(1, ...all)
    const shape = many => `M-1 ${top}${many.map((n, i) => `L${i} ${top - n}`).join('')}V${top}Z`
    return el('div', { class: 'timeline-hill', 'aria-hidden': 'true' },
      el('span', { class: 'timeline-column timeline-wide' }, 'Alive in each year'),
      el('div', { class: 'timeline-rise' },
        svg('svg', { viewBox: `0 0 ${high - low} ${top}`, preserveAspectRatio: 'none' },
          svg('path', { class: 'unsure', d: shape(all) }), svg('path', { d: shape(numbers(lives().map(one => one.firm))) })),
        el('span', { class: 'timeline-line' })))
  }

  function chart() {
    const { low, high, first, last, x } = known(), span = high - low, base = span <= 60 ? 10 : span <= 140 ? 25 : 50
    const marks = kind => Array.from({ length: Math.floor(high / base) - Math.ceil(low / base) + 1 }, (_, i) => (Math.ceil(low / base) + i) * base)
      .map(year => set(el('span', { class: kind, 'data-year': year }, kind === 'timeline-tick' ? year : null), { '--from': `${x(year)}%` }))
    const step = (key, arrow) => el('button', { type: 'button', 'data-key': `timeline-${key}`, 'aria-describedby': 'timeline-shown' }, arrow)
    const before = step('before', '‹'), after = step('after', '›')
    const slider = el('span', {
      class: 'timeline-year', role: 'slider', tabindex: 0, 'data-key': 'timeline-year',
      'aria-label': 'Year', 'aria-valuemin': first, 'aria-valuemax': last,
    })
    const handle = el('div', { class: 'timeline-handle' }, before, slider, after)
    const scale = el('div', { class: 'timeline-scale' }, marks('timeline-tick'), handle)
    const answer = el('div', { class: 'timeline-panel' }), stories = el('div', { class: 'timeline-stories' })
    const lanes = SIDES.map(lane).filter(Boolean)
    const way = el('button', { type: 'button', class: 'timeline-more timeline-seek timeline-wide', 'data-key': 'timeline-seek', hidden: true })
    const box = el('div', { class: 'timeline-chart' }, answer, hill(),
      el('div', { class: 'timeline-axis' }, way,
        el('span', { class: 'timeline-column timeline-wide', 'aria-hidden': 'true' }, 'Age'), scale),
      el('div', { class: 'timeline-lanes' },
        el('div', { class: 'timeline-ground timeline-wide', 'aria-hidden': 'true' }, marks('timeline-grid'), el('span', { class: 'timeline-line' })), lanes),
      stories)
    const drawn = new Map([...box.querySelectorAll('[data-life]')].map(node => [node.dataset.life, node]))
    const rows = lives().map(one => [one, drawn.get(one.id)])

    // Years that stand under the handle, or too close to each other, are not written.
    let wide = 0
    function space() {
      const each = wide / span, every = [1, 2, 4, 10, 20].map(n => n * base).find(n => n * each >= 42) || base * 40
      const middle = Math.min(wide - handle.offsetWidth / 2, Math.max(handle.offsetWidth / 2, x(chosen) / 100 * wide))
      for (const mark of box.querySelectorAll('[data-year]')) {
        const year = +mark.dataset.year, off = Math.abs(x(year) / 100 * wide - middle)
        mark.classList.toggle('off', year % every !== 0 || (mark.parentNode === scale && off < handle.offsetWidth / 2 + 24))
      }
    }

    // When nobody who was alive in the year is in sight, a line beside the years leads to the nearest of them, or to the
    // line they are folded under.
    function seek() {
      const top = way.parentNode.getBoundingClientRect().bottom, near = b => b.top > top ? b.top - top : top - b.bottom
      const there = rows.filter(([one]) => alive(one, chosen))
        .map(([, node]) => node.offsetParent ? node : node.closest('.timeline-lane').querySelector('.timeline-fold'))
        .map(node => ({ node, b: node.getBoundingClientRect() })).filter(({ b }) => b.height)
      const [to] = there.sort((a, b) => near(a.b) - near(b.b))
      way.hidden = !to || there.some(({ node, b }) => node.matches('.timeline-life') && b.bottom > top && b.top < innerHeight)
      if (way.hidden) return
      way.textContent = `Alive in ${chosen}: further ${to.b.top > top ? 'down' : 'up'}`
      way.onclick = () => {
        to.node.scrollIntoView({ block: 'center' })
        to.node.querySelector('button').focus({ preventScroll: true })
      }
    }

    // Everything that a year changes. While the handle is dragged only this is done, so that nothing else moves.
    function show() {
      const all = stops(), back = all.filter(y => y < chosen).at(-1), on = all.find(y => y > chosen)
      const many = lives().filter(one => alive(one, chosen)).length
      set(box, { '--at': `${x(chosen)}%` })
      slider.textContent = chosen
      slider.setAttribute('aria-valuenow', chosen)
      slider.setAttribute('aria-valuetext', `${chosen}, ${many} alive`)
      for (const [button, year, word] of [[before, back, 'Previous'], [after, on, 'Next']]) {
        button.setAttribute('aria-disabled', String(year === undefined))
        button.setAttribute('aria-label', year === undefined ? `No ${word.toLowerCase()} dated year` : `${word} dated year, ${year}`)
        button.onclick = () => year !== undefined && pick(year)
      }
      answer.replaceChildren(...panel().filter(Boolean))
      stories.replaceChildren(...[piece('stories', 'year', chosen)].flat().filter(Boolean))
      for (const [one, node] of rows) {
        node.classList.toggle('here', alive(one, chosen))
        node.classList.toggle('may', perhaps(one, chosen))
        node.querySelector('.timeline-life > .timeline-sign').classList.toggle('unsure', !firm(one, chosen))
        node.querySelector('.timeline-age').replaceChildren(...age(one).filter(Boolean))
      }
      for (const node of lanes) {
        const open = node.classList.contains('open'), there = [...node.querySelectorAll('.timeline-life:is(.here, .may)')]
        const few = there.length <= FEW + 1  // a line that hides one person saves nothing
        there.forEach((li, i) => li.classList.toggle('over', !open && !few && i >= FEW))
        node.classList.toggle('nobody', !there.length)
        const over = node.querySelector('.timeline-over'), also = node.querySelector('.timeline-also')
        over.parentNode.hidden = few
        if (!open) over.textContent = `and ${there.length - FEW} more`
        const hid = node.querySelectorAll('.folded.here').length
        if (also) also.textContent = hid && !open ? `, ${hid} of them alive in ${chosen}` : ''
      }
      if (!wide) return
      space()
      seek()
    }

    // The year is dragged by its handle, or by any place in the picture. A press on a bar is for that life, and one
    // beside the bars for the year there, or a dated one close by.
    let held = null
    const yearAt = px => within(Math.round(low + (px - scale.getBoundingClientRect().left) / scale.clientWidth * span))
    const lineAt = () => scale.getBoundingClientRect().left + x(chosen) / 100 * scale.clientWidth
    box.addEventListener('pointerdown', event => {
      if (event.button || event.target.closest('button') || !event.target.closest('.timeline-axis, .timeline-hill, .timeline-track')) return
      const off = event.clientX - lineAt()
      held = { x: event.clientX, off: event.target.closest('.timeline-handle') || Math.abs(off) < 10 ? off : 0, moved: false }
    })
    box.addEventListener('pointermove', event => {
      if (!held || (!held.moved && Math.abs(event.clientX - held.x) < 4)) return
      if (!held.moved) box.setPointerCapture(event.pointerId)
      held.moved = true
      wordy = false
      const year = yearAt(event.clientX - held.off)
      if (year === chosen) return
      chosen = year
      show()
    })
    const drop = () => {
      const moved = held?.moved
      held = null
      if (!moved) return
      slider.focus({ preventScroll: true })  // so that the arrow keys go on from here
      pick(chosen)
    }
    box.addEventListener('pointercancel', drop)
    box.addEventListener('pointerup', event => {
      if (!held || held.moved) return drop()
      held = null
      if (event.target.closest('.timeline-solid, .timeline-fade, .timeline-dot')) {
        const pressed = event.target.closest('[data-life]')
        pressed.querySelector('.timeline-who').focus({ preventScroll: true })
        return press(pressed.dataset.life)
      }
      if (event.target.closest('.timeline-handle')) return
      const off = year => Math.abs(x(year) - x(yearAt(event.clientX))) / 100 * scale.clientWidth
      const near = stops().sort((a, b) => off(a) - off(b))[0]
      pick(off(near) <= 4 ? near : yearAt(event.clientX))
    })
    box.addEventListener('keydown', event => {
      if (event.key === 'Escape' && picked) return press(picked)
      if (event.target !== slider || event.metaKey || event.ctrlKey || event.altKey) return
      const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -10, PageUp: 10, Home: -Infinity, End: Infinity }[event.key]
      if (!step) return
      event.preventDefault()
      pick(within(chosen + step))
    })

    show()
    leaving?.abort()  // the picture before this one
    leaving = new AbortController()
    addEventListener('scroll', seek, { passive: true, signal: leaving.signal })
    const sized = new ResizeObserver(() => {
      wide = scale.clientWidth
      if (!wide) return
      space()
      seek()
    })
    sized.observe(scale)
    leaving.signal.addEventListener('abort', () => sized.disconnect())
    return box
  }

  function legend() {
    const all = lives(), rough = one => one.openStart || one.openEnd || !one.sure || one.from < one.sure[0] || one.sure[1] < one.to
    const item = (kind, words) => el('li', { class: kind }, el('span', { class: 'timeline-sample', 'aria-hidden': 'true' }), words)
    return el('ul', { class: 'timeline-key' },
      all.some(one => one.firm || (!one.sure && dated(one))) ? item('settled', 'Settled') : null,
      all.some(one => !one.settled || String(one.firm) !== String(one.sure) || (!one.sure && !dated(one)))
        ? item('unsure', 'Not settled yet') : null,
      all.some(rough) ? item('rough timeline-wide', 'Fades where no exact date is known') : null)
  }

  // Everything again as a list

  // How many links of these people are settled, said once over them: the fewer are named. Nothing where all are.
  function standing(some) {
    const named = found => found.map(one => nameOf(one.id)).join(', ')
    const settled = some.filter(one => one.settled), open = some.filter(one => !one.settled)
    if (!open.length) return null
    const words = !settled.length ? 'None of these links is settled yet.'
      : settled.length <= open.length ? `Settled so far, ${settled.length} of ${some.length}: ${named(settled)}.`
        : `Not settled yet, ${open.length} of ${some.length}: ${named(open)}.`
    return el('p', { class: 'timeline-settled' }, words)
  }

  // One event: when, what, who and where, and the way to the proof.
  function line(e) {
    const proof = e.claim && claim(e.claim)
    const told = proof && (proof.rating === 'family' || proof.rating === 'vouched')
    return el('li', { 'data-event': e.id },
      el('b', { class: 'timeline-date' }, day(e.date)),
      el('div', {},
        el('p', {}, sign(e.sure), e.what === 'other' ? null : `${EVENT[e.what]}: `,
          e.people.map((id, i) => [i ? ' and ' : null, personLink(id, `all-${e.id}-${id}`)]),
          e.what === 'other' ? `: ${e.summary}` : e.place ? `, ${e.place}` : null, unsaid(e.sure)),
        told || proof ? el('p', { class: 'timeline-aside' },
          told ? badge(proof.rating) : null, proof ? proofLink(proof, `all-proof-${e.id}`) : null) : null))
  }

  // By side and in time order: it says all the picture says, without the picture. Closed, so that nobody scrolls through
  // all of it to reach the end of the page.
  function inOrder() {
    const undated = data().undated || []
    const part = (key, name, many, ...inside) => el('details', { class: 'timeline-side', 'data-open': key },
      el('summary', { 'data-key': key }, el('h3', {}, name), el('span', { class: 'n' }, many)), inside)
    return el('section', { class: 'timeline-all' },
      el('h2', {}, 'In order of time'),
      SIDES.map(n => {
        const some = events().filter(e => side(e) === n).sort(byTime)
        if (!some.length) return null
        const node = part(`timeline-side-${n}`, [n ? quarter(n) : null, laneName(n)], count(some.length, 'event'),
          standing(lives().filter(one => one.side === n)), el('ol', { class: 'timeline-rows' }, some.map(line)))
        node.dataset.branch = n
        return node
      }),
      undated.length ? part('timeline-undated', 'No date of their own yet', count(undated.length, 'person', 'people'),
        el('ul', { class: 'columns timeline-undated' }, undated.map(id => el('li', {}, personLink(id, `undated-${id}`))))) : null)
  }

  function page() {
    chosen = within(chosen ?? opening())
    if (picked && !lives().some(one => one.id === picked)) picked = null
    if (arriving) {
      arriving = false
      const one = lives().find(found => found.id === picked)
      if (one && !one.shown) opened.add(one.side)
      requestAnimationFrame(() => {
        const pressed = document.querySelector('.timeline-life.pressed')
        pressed?.scrollIntoView({ block: 'center' })
        pressed?.querySelector('.timeline-who').focus({ preventScroll: true })
      })
    }
    return [
      el('header', { class: 'head timeline-head' },
        el('h1', { tabindex: -1 }, 'Timeline'),
        el('p', { class: 'lead' }, 'Drag the year to see who was alive together.'), legend()),
      chart(),
      el('p', { class: 'note timeline-note' }, 'Somebody counts as alive from the first to the last year in which a record ' +
        'shows them alive, also by the birth of a child, and nobody after their death.'),
      inOrder(),
    ]
  }

  return {
    ready: () => events().length > 0,
    open(view, arg) {
      if (/^\d{4}$/.test(arg) && +arg !== chosen) {
        chosen = +arg
        wordy = false
      }
      return { title: 'Timeline', key: 'timeline', draw: page }
    },
    // On a person's page, among the buttons beside the name.
    person(id) {
      const one = lives().find(found => found.id === id)
      if (!one) return null
      const year = one.sure ? one.sure[0] : one.from
      return el('a', {
        class: 'button', href: `#/timeline/${year}`, 'data-key': 'to-timeline', 'aria-label': `${nameOf(id)} on the timeline`,
        on: { click: () => { picked = id; arriving = true } },
      }, 'On the timeline')
    },
  }
}
