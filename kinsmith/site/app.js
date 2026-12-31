// Kinsmith, AGPL-3.0-only with an additional permission: see LICENSE and ADDITIONAL-PERMISSION.md at https://github.com/ESoch/kinsmith
'use strict'
;(() => {
  if (!window.KIN) return
  document.getElementById('alone').remove()  // all the files are here

  // Words

  const RATING = {
    confirmed: { word: 'Confirmed', means: 'A second agent checked the records and agrees that they settle it.' },
    probable: { word: 'Probable', means: 'The records point this way and a second agent agrees, but something is still missing.' },
    uncertain: { word: 'Not settled', means: 'There is something to go on, but not enough to say.' },
    family: { word: 'Family account', means: 'The family says so. No record has been checked for it yet.' },
    vouched: { word: 'From the family', means: 'Only the family can say. Nobody searches records about a living person.' },
    rejected: { word: 'Ruled out', means: 'The records show this link does not hold.' },
  }
  const ORDER = ['rejected', 'uncertain', 'family', 'probable', 'vouched', 'confirmed']
  const ACCESS = {
    original: 'Read from the original',
    copy: 'Read from a copy',
    index: 'Read from an index only',
    testimony: 'An account, not a record',
  }
  const EVENT = {
    birth: 'Born', baptism: 'Baptised', marriage: 'Married', death: 'Died', burial: 'Buried',
    residence: 'Lived', migration: 'Moved', occupation: 'Work', military: 'Service', other: 'Noted',
  }
  const ROW = {
    untried: 'Not tried yet', partial: 'Partly read', 'index-only': 'Only the index read', found: 'Found',
    absent: 'Not there', unreadable: 'Cannot be read', blocked: 'Cannot be reached',
  }
  const RESULT = { found: 'Found', absent: 'Nothing found', partial: 'Partly searched', unreadable: 'Unreadable', blocked: 'Blocked' }
  const STATUS = {
    ready: 'Up next', active: 'Being researched', submitted: 'Waiting for a second agent', passed: 'Checked, being added',
    done: 'Finished', blocked: 'Stopped, no answer yet', probable: 'Stopped, with a probable answer',
    stale: 'No longer needed', waiting: 'Waiting for you', asking: 'Still to ask you about',
  }
  // Open questions, counted apart: what to call each group, its states and where it leads.
  const TALLY = [
    ['still being looked for', ['ready', 'active', 'submitted', 'passed'], '#/research'],
    ['waiting for you', ['waiting'], '#/research'],
    ['still to ask you about', ['asking'], '#/research'],
    ['stopped', ['blocked'], '#/research/stopped'],
    ['with a probable answer', ['probable'], '#/research/stopped'],
  ]
  const TRIED = ['found', 'absent', 'unreadable', 'blocked']
  const RECORDS = [
    'Births, marriages and deaths', 'Church registers', 'Census', 'Wills and probate', 'Graves', 'Newspapers',
    'Town, court and government records', 'Family papers and memories', 'Indexes and copies', 'Later books and websites',
    'Other records', 'Pictures of places',
  ]
  const SIDES = ['Father’s father', 'Father’s mother', 'Mother’s father', 'Mother’s mother']
  const OPEN = ['ready', 'waiting', 'asking', 'active', 'submitted', 'passed', 'blocked', 'probable']
  const WORKING = ['active', 'submitted', 'passed']
  const PAGE = 100

  // Building elements. Text from the case only ever becomes text.

  const SVG = 'http://www.w3.org/2000/svg'

  function fill(node, props, kids) {
    for (const [key, value] of Object.entries(props || {})) {
      if (value === null || value === undefined || value === false) continue
      if (key === 'on') for (const [name, act] of Object.entries(value)) node.addEventListener(name, act)
      else node.setAttribute(key, value === true ? '' : value)
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false || kid === '') continue
      node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)))
    }
    return node
  }
  const el = (tag, props, ...kids) => fill(document.createElement(tag), props, kids)
  const svg = (tag, props, ...kids) => fill(document.createElementNS(SVG, tag), props, kids)
  const byId = id => document.getElementById(id)

  const fold = text => String(text).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[łđøðı]/g, c => ({ ł: 'l', đ: 'd', ø: 'o', ð: 'd', ı: 'i' })[c]).replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
  const count = (n, one, many) => `${n.toLocaleString('en')} ${n === 1 ? one : many || one + 's'}`
  const YEAR = /(?<!\d)(1\d{3}|20\d{2})(?!\d)/
  const yearOf = text => (String(text).match(YEAR) || [])[1]
  const rank = rating => ORDER.indexOf(rating)

  function day(text) {
    const found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text || '')
    if (!found) return text || ''
    const month = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
      'November', 'December'][found[2] - 1]
    return `${+found[3]} ${month} ${found[1]}`
  }

  // The case, indexed

  let K, X
  const ui = {
    person: null,
    people: { words: '', side: 'all', rating: 'all', sort: 'name' },
    sources: { words: '', kind: 'all', sort: 'used' },
    research: {},
  }
  let fresh = new Set()

  function load(data) {
    K = data
    const map = rows => new Map(rows.map(row => [row.id, row]))
    X = {
      person: map(K.people), claim: map(K.claims), source: map(K.sources), question: map(K.questions),
      about: new Map(), line: new Map(), search: map(K.searches),
    }
    for (const claim of K.claims.filter(c => !c.bare)) {
      for (const who of new Set([claim.person, claim.other])) {
        if (!X.person.has(who)) continue
        if (!X.about.has(who)) X.about.set(who, [])
        X.about.get(who).push(claim)
      }
    }
    for (const line of [...K.lines].sort((a, b) => a.number - b.number)) {
      if (!X.line.has(line.person)) X.line.set(line.person, line)
    }
    X.depth = Math.max(0, ...K.lines.map(line => line.generation))
    const links = new Map(K.lines.filter(x => x.generation).map(x => [x.claim || x.person + ':' + x.number, x.rating]))
    X.links = [...links.values()]
    X.words = new Map(K.people.map(p => [p.id, fold([p.name, ...p.aliases].join(' '))]))
    // The open question for each place in the tree. One question can cover both parents.
    X.asked = new Map(K.questions.filter(q => OPEN.includes(q.status)).flatMap(q => q.covers.map(place => [place, q])))
  }

  const person = id => X.person.get(id)
  const nameOf = id => (person(id) ? person(id).name : 'someone not recorded')
  const ended = text => /[.!?]$/.test(text) ? text : `${text}.`  // "Jr." needs no second full stop
  // The records behind these readings. What somebody told, aloud or in a printed history, is not one.
  const recordsIn = readings => new Set(readings.filter(r => r.access !== 'testimony')
    .map(r => (X.source.get(r.source) || {}).record || r.source))
  const recordsOf = claim => recordsIn(claim.evidence)

  // A baptism and a burial keep their own names: neither is a birth or a death.
  const YEAR_OF = { birth: 'born', baptism: 'baptised', death: 'died', burial: 'buried' }

  // The years beside a name: "1889 – 1958", or "born about 1830, buried 1891". `p.years` holds them as chronicle.py
  // chose them. Each is a piece of its own, so that a line breaks between them.
  function lifeYears(p) {
    if (!p.years.length) return p.life === 'living' ? ['living'] : []
    const pair = p.years.map(y => y.event).join() === 'birth,death', last = p.years.length - 1
    return p.years.map((y, i) => `${pair ? '' : `${YEAR_OF[y.event]} `}${y.date}${i === last ? '' : pair ? ' –' : ','}`)
  }

  const unsettled = rating => RATING[rating].word.toLowerCase()
  // What is not settled among them, said once: "birth not settled", or "dates not settled" where it is both.
  function doubt(p) {
    const open = p.years.filter(y => y.mark)
    if (!open.length) return null
    const rating = open.some(y => y.mark === 'uncertain') ? 'uncertain' : open[0].mark
    return { rating, words: `${open.length > 1 ? 'dates' : open[0].event} not settled` }
  }

  const sign = (rating, words) =>
    el('span', { class: 'year-mark', role: 'img', 'aria-label': words, title: words }, mark(rating))
  // Words with a sign behind them, which a line never leaves alone: it goes over with the word before it.
  function signed(words, after) {
    if (!after) return words
    const at = words.lastIndexOf(' ') + 1
    return [words.slice(0, at), el('span', { class: 'whole' }, words.slice(at), after)]
  }
  // One sign at most, after the last year.
  function years(p) {
    const found = lifeYears(p), open = doubt(p)
    return found.map((words, i) => [i ? ' ' : null, el('span', { class: 'life-part' },
      signed(words, open && i === found.length - 1 ? sign(open.rating, open.words) : null))])
  }
  // The same where only words can stand.
  const yearsText = p => {
    const open = doubt(p)
    return lifeYears(p).join(' ') + (open ? ` (${open.words})` : '')
  }

  function surname(name) {
    if (!name || name === 'Living person' || name === 'Name withheld') return ''
    const words = name.split(',')[0].split(/\s+of\s+/i)[0].trim().split(/\s+/)
    while (words.length > 1 && /^(jr|sr|ii|iii|iv)\.?$/i.test(words[words.length - 1])) words.pop()
    return words[words.length - 1]
  }

  const headName = n => {
    const head = K.lines.filter(x => x.number === n + 3).sort((a, b) => rank(b.weakest) - rank(a.weakest))[0]
    return head ? surname(nameOf(head.person)) : ''
  }

  // A side is known by its surname, unless an earlier side already has that one.
  function sideName(n) {
    const name = headName(n)
    return name && [1, 2, 3, 4].slice(0, n - 1).every(m => headName(m) !== name) ? name : SIDES[n - 1]
  }

  const sidePeople = n => K.people.filter(p => p.branch === n)

  const inFamily = p => p.id === K.root || p.branch !== null

  // What to call someone who is not on a direct line.
  function outside(p) {
    if (p.id === K.root) return 'Start'
    if (inFamily(p)) return 'Relative'
    const ruledOut = (X.about.get(p.id) || []).some(c => c.kind === 'parent' && c.other === p.id && c.rating === 'rejected')
    return ruledOut ? 'Ruled out as a parent' : 'Not linked to the family'
  }

  function conclusion(claim) {
    if (claim.kind === 'parent') {
      const named = nameOf(claim.other), role = claim.role
      const child = nameOf(claim.person) === 'Name withheld' ? 'someone whose name is withheld' : nameOf(claim.person)
      const parent = named === 'Name withheld' ? 'someone whose name is withheld'
        : named.includes(', ') ? `${named},` : named
      const who = parent[0].toUpperCase() + parent.slice(1)
      return {
        confirmed: ended(`${who} was the ${role} of ${child}`),
        probable: ended(`${who} was probably the ${role} of ${child}`),
        uncertain: ended(`${who} may have been the ${role} of ${child}`),
        family: ended(`The family says ${parent} was the ${role} of ${child}`),
        vouched: ended(`The family says ${parent} was the ${role} of ${child}`),
        rejected: ended(`${who} was not the ${role} of ${child}`),
      }[claim.rating]
    }
    return claim.summary || [EVENT[claim.event] || (claim.kind === 'marriage' ? 'Marriage' : 'Family'), claim.date, claim.place]
      .filter(Boolean).join(', ')
  }

  // A relatives' copy says one time that it holds less than was read, and leaves the gaps empty.
  const named = source => source.citation || 'A source not named in this copy'
  const lost = claim => claim.less || claim.evidence.some(r => X.source.has(r.source) && !X.source.get(r.source).citation)
  const leftOut = yes => yes && K.left_out ? el('p', { class: 'note' }, K.left_out) : null

  // Small pieces

  // A bar with softened corners: x, y, width and height.
  const block = (x, y, w, h, r = 0.4) => `M${x + r} ${y}h${w - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${h - 2 * r}a${r} ${r} 0 0 1 ${-r} ${r}` +
    `h${2 * r - w}a${r} ${r} 0 0 1 ${-r} ${-r}v${2 * r - h}a${r} ${r} 0 0 1 ${r} ${-r}Z`

  // The link, close up: two bars side by side, and what holds them. A broad band is confirmed, a thin one probable,
  // speech marks are the family's word, a gap is open, and a cut is ruled out.
  const bars = (upper, lower) => [4, 8].map(x => block(x, 0, 3, upper) + block(x, lower, 3, 16 - lower)).join('')
  const SAID = 'M9.66 12.22Q8.61 12.09 8.12 11.38Q7.63 10.68 7.63 9.67Q7.63 8.89 7.97 8.05Q8.3 7.22 8.8 6.41Q9.29 5.61 9.83 4.93Q10.37 4.25 10.77 3.81L12.76 3.77Q12.38 4.53 12.07 5.4Q11.76 6.26 11.58 7.14Q11.41 8.02 11.41 8.8Q11.41 9.56 11.5 10.39Q11.59 11.22 11.76 12.08L9.66 12.22ZM4.28 12.22Q3.2 12.09 2.73 11.38Q2.25 10.68 2.25 9.67Q2.25 8.89 2.58 8.05Q2.92 7.22 3.42 6.41Q3.91 5.61 4.45 4.93Q4.99 4.25 5.39 3.81L7.36 3.77Q6.97 4.53 6.68 5.4Q6.38 6.26 6.2 7.14Q6.01 8.02 6.01 8.8Q6.01 9.56 6.1 10.39Q6.18 11.22 6.38 12.08L4.28 12.22Z'
  const CUT = 'M4 0H7V6.1L4 7.9ZM8 0H11V3.7L8 5.5ZM4 12.3 7 10.5V16H4ZM8 9.9 11 8.1V16H8ZM.5 11.4 14.5 3V4.6L.5 13Z'
  const SIGN = {
    confirmed: { bar: bars(5, 11), band: block(1, 6, 13, 4) },
    probable: { bar: bars(6, 10), band: block(1, 7, 13, 2) },
    vouched: { bar: bars(3, 13), said: SAID },
    family: { bar: bars(3, 13), said: SAID },
    uncertain: { open: bars(5, 11) },
    rejected: { bar: CUT },
  }

  function mark(rating, more = '') {
    const parts = Object.entries(SIGN[rating] || { open: block(3.5, 7, 8, 2) })
    return svg('svg', { class: `mark r-${rating || 'none'}${more}`, viewBox: '0 0 15 16', 'aria-hidden': 'true' },
      parts.map(([name, d]) => svg('path', { class: name, d })))
  }
  const speech = () => svg('svg', { class: 'words', viewBox: '2 3 11 10', 'aria-hidden': 'true' }, svg('path', { d: SAID }))

  // What a second agent checked and confirmed carries the band beside the words "Checked by".
  const banded = claim => claim.kind !== 'fact' && claim.rating === 'confirmed' && claim.review
  const badge = rating => el('span', { class: 'badge' }, mark(rating), RATING[rating]?.word || 'Not rated')
  const personLink = (id, key) =>
    person(id) ? el('a', { href: `#/person/${id}`, 'data-key': key }, nameOf(id)) : el('span', {}, nameOf(id))
  const proofLink = (claim, key, text) =>
    el('a', { class: 'more', href: `#/proof/${claim.id}`, 'data-key': key }, text || 'See the proof')
  const sideTag = p => p.branch ? el('span', { class: 'side' }, quarter(p.branch), sideName(p.branch) + ' side') : null
  const empty = (...text) => el('p', { class: 'empty' }, ...text)
  const freshClass = (base, id) => fresh.has(id) ? base + ' fresh' : base

  // Which quarter of the round view a branch fills.
  function quarter(n) {
    const parts = ['M11 11V1A10 10 0 0 0 1 11Z', 'M11 13H1A10 10 0 0 0 11 23Z', 'M13 11H23A10 10 0 0 0 13 1Z', 'M13 13V23A10 10 0 0 0 23 13Z']
    return svg('svg', { class: 'quarter', viewBox: '0 0 24 24', 'aria-hidden': 'true' },
      parts.map((d, i) => svg('path', { class: i === (n - 1) % 4 ? 'here' : null, d })))
  }

  function links(source) {
    const found = []
    if (source.file) {
      const href = '../' + source.file.split('/').map(encodeURIComponent).join('/')
      found.push(el('a', { href, target: '_blank', rel: 'noopener', 'data-key': `file-${source.id}` }, 'Open the saved copy'))
    }
    if (source.url.startsWith('https://')) {
      found.push(el('a', { href: source.url, target: '_blank', rel: 'noopener noreferrer', 'data-key': `web-${source.id}` }, 'View online'))
    }
    return found.length ? el('span', { class: 'links' }, found) : null
  }

  // The radar

  const HEART = 15
  const ARCS = [[-176, -94], [94, 176], [-86, -4], [4, 86]]

  function layout() {
    const nodes = K.lines.map(line => ({ line, person: line.person, number: line.number, depth: line.generation, kids: [] }))
    const byNumber = new Map()
    for (const node of nodes) {
      if (!byNumber.has(node.number)) byNumber.set(node.number, [])
      byNumber.get(node.number).push(node)
    }
    for (const node of nodes) {
      if (!node.depth) continue
      const below = byNumber.get(Math.floor(node.number / 2)) || []
      node.from = below.find(b => person(b.person).parents.some(p => p.id === node.person)) || below[0]
      node.from?.kids.push(node)
    }
    for (const node of [...nodes]) {
      for (const [offset, role] of [[0, 'father'], [1, 'mother']]) {
        const number = node.number * 2 + offset
        const question = X.asked.get(`${node.person}-${role}`)
        if (!question || node.kids.some(k => k.number === number)) continue
        const gap = { empty: true, question, number, depth: node.depth + 1, kids: [], from: node }
        node.kids.push(gap)
        nodes.push(gap)
      }
    }
    for (const node of nodes) node.kids.sort((a, b) => a.number - b.number)
    const mass = node => (node.mass = node.kids.length ? node.kids.reduce((sum, k) => sum + mass(k), 0) : node.empty ? 0.6 : 1)
    const root = nodes.find(n => n.number === 1)
    mass(root)
    const depth = Math.max(4, ...nodes.map(n => n.depth))  // a small tree fills its circle
    const gap = Math.min(70, 280 / depth)
    const radius = d => (d ? 22 + gap * d : 0)
    root.angle = 0
    root.side = 0
    const parents = root.kids
    parents.forEach((node, i) => {
      const same = parents.filter(p => p.number === node.number)
      node.angle = (node.number === 2 ? 180 : 0) + (same.indexOf(node) - (same.length - 1) / 2) * 14
      node.side = 0
    })
    const place = (node, from, to, side) => {
      node.angle = (from + to) / 2
      node.side = side
      let at = from
      for (const kid of node.kids) {
        const end = at + ((to - from) * kid.mass) / node.mass
        place(kid, at, end, side)
        at = end
      }
    }
    for (let side = 1; side <= 4; side++) {
      const heads = parents.flatMap(p => p.kids).filter(n => n.number === side + 3)
      const total = heads.reduce((sum, n) => sum + n.mass, 0)
      let at = ARCS[side - 1][0]
      for (const head of heads) {
        const end = at + ((ARCS[side - 1][1] - ARCS[side - 1][0]) * head.mass) / total
        place(head, at, end, side)
        at = end
      }
    }
    const size = nodes.length > 300 ? 3.1 : nodes.length > 160 ? 3.9 : nodes.length > 70 ? 4.6 : nodes.length > 30 ? 6 : 9
    const rows = new Map()
    for (const node of nodes) {
      if (!node.side) continue
      const key = `${node.side}/${node.depth}`
      if (!rows.has(key)) rows.set(key, [])
      rows.get(key).push(node)
    }
    for (const row of rows.values()) {
      const [a, z] = ARCS[row[0].side - 1]
      row.sort((x, y) => x.angle - y.angle)
      const step = Math.min((z - a) / row.length, ((size * 2 + 2.5) / radius(row[0].depth)) * (180 / Math.PI))
      row.forEach((n, i) => { n.angle = Math.max(n.angle, i ? row[i - 1].angle + step : a + step / 2) })
      for (let i = row.length - 1; i >= 0; i--) {
        row[i].angle = Math.min(row[i].angle, i < row.length - 1 ? row[i + 1].angle - step : z - step / 2)
      }
    }
    for (const node of nodes) {
      const angle = (node.angle * Math.PI) / 180
      node.x = +(Math.cos(angle) * radius(node.depth)).toFixed(2)
      node.y = +(Math.sin(angle) * radius(node.depth)).toFixed(2)
    }
    return { nodes, root, size, rings: Array.from({ length: depth }, (_, i) => radius(i + 1)) }
  }

  const graticule = rings => svg('g', { class: 'graticule' }, rings.map(r => svg('circle', { r })))

  // One link in the round view: a bar between two people, and what holds it. Where somebody is still to be found, or
  // the link is open, the bar has a gap.
  function strand(node, rating, size) {
    const { from } = node, dx = node.x - from.x, dy = node.y - from.y
    const start = (from.depth ? size : HEART) + 1.5, end = Math.hypot(dx, dy) - size - 1.5
    const turn = (Math.atan2(dy, dx) * 180) / Math.PI, run = end - start, middle = (start + end) / 2
    const g = svg('g', { class: `strand ${rating}`, transform: `translate(${from.x} ${from.y}) rotate(${turn.toFixed(2)})` })
    const box = (name, x, w, h, rx) => w > 0 && g.append(svg('rect', {
      class: name, x: x.toFixed(2), y: (-h / 2).toFixed(2), width: w.toFixed(2), height: h.toFixed(2), rx,
    }))
    const wide = Math.min(size * 1.15, run * 0.34), thick = Math.max(1.3, size * 0.5), band = ['confirmed', 'probable'].includes(rating)
    const half = { confirmed: wide / 2, probable: wide / 6, uncertain: run * 0.2, lead: run * 0.26 }[rating] ?? wide * 0.8
    const clear = half + (band ? Math.min(2, size * 0.24) : 0)
    box('trail', start, run, size * 2, 1)
    box('bar', start, middle - clear - start, thick, 0.5)
    box('bar', middle + clear, end - middle - clear, thick, 0.5)
    if (band) box('band', middle - half, half * 2, size * 2, 1)
    else if (SIGN[rating]?.said) {
      const place = `translate(${middle.toFixed(2)} 0) rotate(${(-turn).toFixed(2)}) scale(${(size / 6).toFixed(2)}) translate(-7.5 -8)`
      g.append(svg('path', { class: 'said', transform: place, d: SAID }))
    }
    return g
  }

  const lineWords = rating => rating === 'vouched' ? 'from the family' : `${RATING[rating].word.toLowerCase()} line`

  const reads = (node) =>
    `${nameOf(node.person)}, ${generationName(node.depth).toLowerCase()}, ${RATING[node.line.weakest]?.word.toLowerCase() || 'start'}`

  function generationName(depth) {
    const named = ['Starting person', 'Parent', 'Grandparent', 'Great-grandparent']
    return depth < named.length ? named[depth] : `${depth - 2}× great-grandparent`
  }

  function radar(chosen, small) {
    const { nodes, root, size, rings } = layout()
    const picture = svg('svg', {
      class: small ? 'stars small' : 'stars', viewBox: '-326 -326 652 652',
      role: small ? 'img' : 'group',
      'aria-label': small
        ? `The shape of the tree: ${count(K.lines.length - 1, 'ancestor')} found, one ring for each generation`
        : 'Radar of ancestors. One ring is one generation. Use the arrow keys to move between people.',
    })
    picture.append(graticule(rings))
    const tracked = new Set()
    if (!small) {
      for (let node = nodes.find(n => !n.empty && n.person === chosen); node; node = node.from) tracked.add(node)
    }
    const strands = svg('g', {}), dots = svg('g', {})
    const focusable = nodes.find(n => !n.empty && n.person === chosen && n.depth) || root.kids[0]
    for (const node of nodes) {
      if (node === root) continue
      const rating = node.empty ? 'lead' : node.line.weakest
      const link = strand(node, rating, size)
      if (tracked.has(node)) link.classList.add('tracked')
      strands.append(link)
      if (node.empty) {
        const tick = svg('circle', { class: 'gap', cx: node.x, cy: node.y, r: size - 1 })
        if (small) dots.append(tick)
        else {
          dots.append(svg('a', { href: `#/question/${node.question.id}`, tabindex: -1, class: 'hole' },
            svg('title', {}, `${node.question.status === 'asking' ? STATUS.asking : node.question.family ? 'Not looked for' : 'Not found yet'}: ${node.question.title}`),
            svg('circle', { class: 'catch', cx: node.x, cy: node.y, r: size + 4 }), tick))
        }
        continue
      }
      const current = node.person === chosen
      const star = svg('g', {
        transform: `translate(${node.x} ${node.y})`,
        class: freshClass(`star ${rating}${tracked.has(node) ? ' tracked' : ''}${current && !small ? ' current' : ''}`, node.person),
      })
      if (!small) star.append(svg('title', {}, reads(node)), svg('circle', { class: 'catch', r: size + 4 }), svg('circle', { class: 'trail', r: size + 4 }), svg('circle', { class: 'halo', r: size + 3.6 }))
      star.append(svg('circle', { class: 'dot', r: size }))
      if (!small) {
        fill(star, {
          role: 'button', tabindex: node === focusable ? 0 : -1, 'aria-label': reads(node), 'aria-pressed': String(current),
          'data-key': `star-${node.number}-${node.person}`,
          on: { click: () => choose(node.person), keydown: event => steer(event, node, nodes) },
        }, [])
      }
      dots.append(star)
    }
    picture.append(strands, dots)
    const centre = svg('g', { class: `heart${!small && chosen === K.root ? ' current' : ''}` }, svg('circle', { class: 'dot', r: HEART }))
    if (!small) {
      fill(centre, {
        role: 'button', tabindex: chosen === K.root ? 0 : -1, 'aria-label': `The starting person, ${nameOf(K.root)}`,
        'data-key': 'star-root', 'aria-pressed': String(chosen === K.root),
        on: { click: () => choose(K.root), keydown: event => steer(event, root, nodes) },
      }, [])
    }
    picture.append(centre)
    return small ? picture : el('div', { class: 'round' }, picture, [1, 2, 3, 4].map(side => corner(side, nodes)))
  }

  // The name of a branch, in the corner beside its quarter. The arrow keys reach its people; a click is a short cut.
  function corner(side, nodes) {
    const head = nodes.find(n => !n.empty && n.number === side + 3), many = sidePeople(side).length
    const words = [el('b', {}, sideName(side)), el('small', {}, many ? count(many, 'person', 'people') : 'none yet')]
    const place = `corner${side > 2 ? ' right' : ''}${side % 2 ? '' : ' low'}`
    return head ? el('button', { type: 'button', class: place, tabindex: -1, on: { click: () => choose(head.person) } }, words)
      : el('div', { class: place }, words)
  }

  function steer(event, node, nodes) {
    const people = nodes.filter(n => !n.empty)
    let next = null
    if (event.key === 'Enter' || event.key === ' ') next = node
    else if (event.key === 'ArrowUp') next = node.kids.find(k => !k.empty)
    else if (event.key === 'ArrowDown') next = node.from
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      const ring = people.filter(n => n.depth === node.depth).sort((a, b) => a.angle - b.angle)
      next = ring[(ring.indexOf(node) + (event.key === 'ArrowRight' ? 1 : ring.length - 1)) % ring.length]
    } else return
    event.preventDefault()
    if (!next) return
    choose(next.person, next.depth ? `star-${next.number}-${next.person}` : 'star-root')
  }

  function choose(id, focus) {
    const mode = location.hash.startsWith('#/pedigree') ? 'pedigree' : 'radar'
    go(`#/${mode}/${id}`, { focus })
  }

  // Views

  function home() {
    if (!K.claims.length && K.lines.length === 1) return welcome()
    const year = K.earliest
    const sure = X.links.filter(r => r === 'confirmed').length
    const stats = [
      [K.people.length.toLocaleString('en'), K.people.length === 1 ? 'person' : 'people', '#/people'],
      year ? [year.year, year.proved ? 'earliest year' : 'earliest year, not settled', '#/tree'] : [X.depth, X.depth === 1 ? 'generation back' : 'generations back', '#/tree'],
      [sure, `of ${count(X.links.length, 'link')} confirmed`, '#/tree'],
    ]
    const cover = coverOf('A family history in four branches',
      el('div', { class: 'stats' }, stats.map(([big, small, href], i) =>
        el('a', { href, 'data-key': `stat-${i}` }, el('b', {}, big), ' ', small))),
      el('div', { class: 'actions' },
        el('a', { class: 'primary', href: '#/tree', 'data-key': 'go-tree' }, 'Explore the tree'),
        K.share
          ? el('a', { href: '#/people', 'data-key': 'go-people' }, 'Browse everyone')
          : el('a', { href: '#/research', 'data-key': 'go-research' }, 'See the research')),
      el('a', { class: 'portrait-radar', href: '#/tree', 'data-key': 'mini-radar', 'aria-label': 'Open the tree' }, radar(null, true)))
    const waiting = openNeeds()
    cover.classList.add('home')
    return [
      cover,
      sidesRow(),
      waiting.length ? el('section', { class: 'waiting' },
        el('h2', {}, 'Waiting for you'),
        el('div', { class: 'needs' }, waiting.slice(0, 3).map(need => needCard(need))),
        waiting.length > 3 ? el('a', { class: 'more', href: '#/research', 'data-key': 'all-needs' }, `All ${waiting.length} things`) : null) : null,
      piece('stories', 'home'),
      el('div', { class: 'split' }, lately(), standing()),
    ]
  }

  function coverOf(imprint, ...content) {
    const art = content.pop()
    return el('section', { class: 'cover' },
      el('div', { class: 'cover-type' },
        el('p', { class: 'imprint' }, imprint),
        el('h1', { tabindex: -1, class: K.title.length > 28 ? 'long' : null }, K.title),
        content),
      art,
      byId('landscape').content.cloneNode(true))
  }

  function welcome() {
    const steps = [
      ['Tell it what you know', 'Your agent asks about parents and grandparents, or reads a family tree file you already have.'],
      ['It searches the records', 'Each link it finds is checked by a second agent before it counts.'],
      ['Watch the tree fill in', 'This page updates by itself. Anything only you can do will show up here.'],
    ]
    return [
      coverOf('A new family history',
        el('p', { class: 'lead' }, `${ended(`It starts with ${nameOf(K.root)}`)} Nothing is proved yet.`),
        K.share ? null : el('div', { class: 'actions' },
          el('a', { class: 'primary', href: '#/research', 'data-key': 'go-research' }, 'See the first questions')),
        el('a', { class: 'portrait-radar', href: '#/tree', 'data-key': 'mini-radar', 'aria-label': 'Open the tree' }, radar(null, true))),
      el('section', { class: 'begin' },
        el('h2', {}, 'What happens next'),
        el('ol', { class: 'steps' }, steps.map(([head, text]) => el('li', {}, el('h3', {}, head), el('p', {}, text))))),
    ]
  }

  function sidesRow() {
    return el('nav', { class: 'sides', 'aria-label': 'The four sides of the family' }, [1, 2, 3, 4].map(n => {
      const head = K.lines.find(x => x.number === n + 3)
      const ratings = new Map(K.lines.filter(x => x.generation && person(x.person).branch === n).map(x => [x.person, x.rating]))
      const sure = [...ratings.values()].filter(r => r === 'confirmed').length
      const many = sidePeople(n).length
      const empty = K.share ? '#/people' : '#/research'
      return el('a', { href: head ? `#/radar/${head.person}` : empty, 'data-key': `side-${n}` },
        quarter(n),
        el('span', {}, el('strong', {}, sideName(n)),
          el('small', {}, many ? `${count(many, 'person', 'people')}, ${count(sure, 'link')} confirmed` : 'Not found yet')))
    }))
  }

  // An agent is named by what it does. Its own name is only a tooltip.
  const who = (role, agent) => el('span', { class: 'who', title: agent }, role)

  function openCounts(sep) {
    const counted = ([words, states, href]) => [K.questions.filter(q => states.includes(q.status)).length, words, href]
    return TALLY.map(counted)
      .filter(([n]) => n)
      .flatMap(([n, words, href], i) =>
        [i ? sep : null, el('a', { href, 'data-key': `tally-${words}` }, `${n} ${words}`)])
  }

  function lately() {
    const found = K.claims.filter(c => c.review && !c.bare && c.kind !== 'fact' && ['confirmed', 'probable', 'rejected'].includes(c.rating))
      .sort((a, b) => b.review.date.localeCompare(a.review.date) || +b.id.slice(1) - +a.id.slice(1)).slice(0, 5)
    return el('section', { class: 'lately' },
      el('h2', {}, 'Found lately'),
      found.length ? el('ul', { class: 'rows' }, found.map(claim => el('li', { class: freshClass('', claim.id) },
        el('a', { href: `#/proof/${claim.id}`, 'data-key': `late-${claim.id}` },
          el('span', { class: 'title' }, conclusion(claim)),
          el('span', { class: 'meta' }, badge(claim.rating), day(claim.review.date))))))
        : empty(K.checked ? 'A second agent has reviewed a search. No link has been proved or ruled out yet.'
          : 'Nothing has been checked by a second agent yet.'))
  }

  function standing() {
    const tally = shownRatings(X.links).map(r => [r, X.links.filter(x => x === r).length])
    const meter = el('div', { class: 'meter', role: 'img', 'aria-label': tally.map(([r, n]) => `${n} ${RATING[r].word}`).join(', ') },
      tally.filter(([, n]) => n).map(([r, n]) => {
        const bar = el('i', { class: `r-${r}`, title: `${RATING[r].word}: ${n}` })
        bar.style.flexGrow = n
        return bar
      }))
    const lines = new Set(K.lines.map(x => x.claim))
    const told = K.claims.filter(c => lines.has(c.id) && c.rating === 'uncertain' && c.evidence.length && !recordsOf(c).size)
    const open = openCounts(', ')
    const working = K.questions.filter(q => WORKING.includes(q.status))
    return el('section', { class: 'standing' },
      el('h2', {}, 'How sure it is'),
      X.links.length ? [meter, el('dl', { class: 'legend' }, tally.map(([r, n]) =>
        el('div', {}, el('dt', {}, mark(r), RATING[r].word), el('dd', {}, n))))] : empty('No links yet.'),
      told.length ? el('p', { class: 'note' },
        `${count(told.length, 'link')} found only in a printed history, a family tree or another account so far, not in a record.`) : null,
      open.length ? el('p', { class: 'note' }, 'Open questions: ', open, '.') : null,
      working.length ? [el('h3', {}, 'Being worked on now'), el('ul', { class: 'plain' }, working.slice(0, 4).map(q =>
        el('li', {}, el('a', { href: `#/question/${q.id}`, 'data-key': `now-${q.id}` }, q.title))))] : null,
      piece('stats', 'home'))
  }

  // Tree

  function tree(mode, id) {
    const chosen = person(id) ? id : person(ui.person) ? ui.person : K.root
    ui.person = chosen
    const tab = (name, label, icon) =>
      el('a', { href: `#/${name}/${chosen}`, 'data-key': `mode-${name}`, 'aria-current': mode === name ? 'true' : null }, icon, label)
    const treeIcon = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, svg('path', { d: 'M10.6 23V19.4C10.6 15.2 8.6 14.2 6 12.9 3.2 11.5 1.6 9.6 1.6 6V1H4.8V6C4.8 8.3 5.7 9.2 7.6 10.1 9.4 11 10.9 11.9 12 13.5 13.1 11.9 14.6 11 16.4 10.1 18.3 9.2 19.2 8.3 19.2 6V1H22.4V6C22.4 9.6 20.8 11.5 18 12.9 15.4 14.2 13.4 15.2 13.4 19.4V23Z' }))
    const radarIcon = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' },
      svg('path', { 'fill-rule': 'evenodd', d: 'M12 1a11 11 0 1 0 0 22 11 11 0 1 0 0-22Zm0 2.4a8.6 8.6 0 1 1 0 17.2 8.6 8.6 0 1 1 0-17.2ZM12 7.6a4.4 4.4 0 1 0 0 8.8 4.4 4.4 0 1 0 0-8.8Z' }))
    const sheet = mode === 'radar'
      ? el('div', { class: 'sky' }, radar(chosen),
        el('p', { class: 'key' }, ...[['confirmed', 'Confirmed'], ['probable', 'Probable'], ['vouched', 'From the family'], ['uncertain', 'Open']]
          .filter(([r]) => r !== 'vouched' || K.lines.some(x => ['vouched', 'family'].includes(x.weakest)))
          .map(([r, t]) => el('span', {}, mark(r), t)), el('span', {}, el('i', { class: 'tick' }), 'Not found yet')),
        el('p', { class: 'note' }, 'A line shows the least certain link between that person and the starting person.',
          K.lines.some(x => x.rating === 'vouched') ? ' A link only the family can vouch for does not count against it.' : null))
      : pedigree(chosen)
    return [
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'Family tree'),
        el('nav', { class: 'toggle', 'aria-label': 'How to show the tree' },
          tab('pedigree', 'Tree', treeIcon), tab('radar', 'Radar', radarIcon))),
      K.cut ? el('p', { class: 'note' }, 'This tree leads back to the same people in so many ways that not all of them ' +
        'are drawn. Every ancestor is here at least once.') : null,
      el('div', { class: 'vista' }, el('div', { class: `sheet ${mode}-sheet` }, sheet), sidePanel(chosen, mode)),
      plainList(),
    ]
  }

  function chooser(chosen) {
    const listed = K.people.filter(p => p.generation !== null || p.id === chosen)
    const byName = (a, b) => a.name.localeCompare(b.name)
    const groups = [['Starting person and parents', p => !p.branch], ...[1, 2, 3, 4].map(n => [sideName(n), p => p.branch === n])]
    const ordered = groups.map(([label, test]) => [label, listed.filter(test).sort(byName)]).filter(([, rows]) => rows.length)
    const flat = ordered.flatMap(([, rows]) => rows.map(p => p.id))
    const step = by => choose(flat[(flat.indexOf(chosen) + by + flat.length) % flat.length])
    const select = el('select', { id: 'chooser', 'data-key': 'chooser', on: { change: e => choose(e.target.value) } },
      ordered.map(([label, rows]) => el('optgroup', { label }, rows.map(p =>
        el('option', { value: p.id, selected: p.id === chosen }, p.name)))))
    return el('div', { class: 'steer' }, el('label', { for: 'chooser' }, 'Choose a person'),
      el('div', {},
        el('button', { type: 'button', 'aria-label': 'Previous person', 'data-key': 'prev', on: { click: () => step(-1) } }, '‹'),
        select,
        el('button', { type: 'button', 'aria-label': 'Next person', 'data-key': 'next', on: { click: () => step(1) } }, '›')))
  }

  function familyRows(p, key) {
    const rows = [['Parents', p.parents], ['Spouse', p.spouses], ['Brothers and sisters', p.siblings], ['Children', p.children]]
    return el('dl', { class: 'kin-rows' }, rows.filter(([, list]) => list.length).map(([label, list]) =>
      el('div', {}, el('dt', {}, label), el('dd', {}, list.slice(0, 12).map(row =>
        el('span', { class: 'relative' },
          row.rating === 'confirmed' ? null : mark(row.rating),
          personLink(row.id, `${key}-${label}-${row.id}`),
          row.rating === 'confirmed' ? null : el('small', {}, RATING[row.rating]?.word))),
      list.length > 12 ? el('span', {}, `and ${list.length - 12} more`) : null))))
  }

  function linkBelow(p) {
    const line = X.line.get(p.id)
    return line && line.claim ? X.claim.get(line.claim) : null
  }

  function sidePanel(chosen, mode) {
    const p = person(chosen), line = X.line.get(chosen), link = linkBelow(p)
    const facts = panelFacts(p)
    return el('aside', { class: 'panel', 'aria-label': 'About the chosen person' },
      chooser(chosen),
      el('p', { class: 'ribbon' }, sideTag(p) || el('span', {}, line ? 'Centre of the tree' : outside(p)),
        line && line.generation ? el('span', {}, generationName(line.generation)) : null),
      el('h2', {}, p.name),
      el('p', { class: 'years' }, years(p)),
      facts.length ? el('ul', { class: 'mini-facts' }, facts.map(f =>
        el('li', {}, el('b', {}, f.label), ' ', el('span', {}, signed(String(f.text || ''), factMark(p, f)))))) : null,
      link ? el('div', { class: freshClass('link-card', link.id) },
        el('p', { class: 'meta' }, badge(link.rating), recordsOf(link).size ? count(recordsOf(link).size, 'record') : unread(link)),
        el('p', { class: 'title' }, conclusion(link)),
        proofLink(link, 'panel-proof')) : null,
      familyRows(p, 'panel'),
      el('p', { class: 'panel-links' },
        el('a', { class: 'more', href: `#/person/${p.id}`, 'data-key': 'panel-profile' }, 'Open the full profile'),
        mode === 'radar' ? el('a', { class: 'more', href: `#/pedigree/${p.id}`, 'data-key': 'panel-tree' }, 'Show in the tree') : null))
  }

  function node(id, label, row, key) {
    const p = person(id)
    return el('a', { class: freshClass('node', id), href: `#/pedigree/${id}`, 'data-key': key },
      el('small', {}, row && row.rating ? mark(row.rating) : null, label,
        row && row.rating && row.rating !== 'confirmed' ? ` · ${(RATING[row.rating]?.word || 'Not rated').toLowerCase()}` : ''),
      el('span', {}, p.name), el('em', {}, years(p)))
  }

  const spread = n => Array.from({ length: n }, (_, i) => ((i + 0.5) / n) * 100)

  // The ratings as a line shows them, the least sure first. The family's word is no record, so it comes before a
  // probable link.
  const DRAWN = ['uncertain', 'family', 'vouched', 'probable', 'confirmed']

  // The line of one person is one bar. Above it opens into two, one for each parent, and what holds each of them says
  // how sure that link is, as in every sign. One line to several people shows the least certain of them, a rating the
  // page does not know is drawn open, and where nobody is recorded there is no line.
  function fork(ends, down = false) {
    const rated = ends.filter(([, rows]) => rows.length)
      .map(([x, rows]) => [x, DRAWN[Math.min(...rows.map(r => DRAWN.indexOf(r.rating)))] || 'uncertain'])
    const two = !down && rated.length === 2
    return el('div', { class: `fork${down ? ' down' : ''}${two ? ' slit' : ''}`, 'aria-hidden': 'true' },
      rated.map(([x, rating]) => {
        const side = x < 49.9 ? 'left' : x > 50.1 ? 'right' : 'straight'
        const line = el('div', { class: `line ${rating} ${side}` },
          el('div', { class: 'way' }, el('i', { class: 'near' }), el('i', { class: 'far' })),
          el('span', { class: `hold ${rating}` }, SIGN[rating].said ? speech() : null))
        line.style.setProperty('--at', `${x}%`)
        line.style.setProperty('--from', `${Math.min(x, 100 - x)}%`)
        return line
      }),
      two ? el('i', { class: `root${rated.every(([, rating]) => rating === 'uncertain') ? ' open' : ''}` }) : null)
  }

  function pedigree(chosen) {
    const p = person(chosen)
    const above = ['father', 'mother'].map(role => {
      const rows = p.parents.filter(x => x.role === role)
      if (rows.length) return el('div', { class: 'slot' }, rows.map(r => node(r.id, role === 'father' ? 'Father' : 'Mother', r, `ped-${r.id}`)))
      const question = X.asked.get(`${p.id}-${role}`) || X.question.get(`${p.id}-${role}`)
      return el('div', { class: 'slot' }, question
        ? el('a', { class: 'node unknown', href: `#/question/${question.id}`, 'data-key': `ped-${role}` },
          el('small', {}, role === 'father' ? 'Father' : 'Mother'),
          el('span', {}, question.status === 'asking' ? 'Not recorded' : question.family ? 'Not looked for' : 'Not found yet'),
          el('em', {}, question.family && question.status !== 'asking' ? 'Only the family can say' : STATUS[question.status]))
        : el('div', { class: 'node unknown' }, el('small', {}, role === 'father' ? 'Father' : 'Mother'), el('span', {}, 'Not recorded')))
    })
    const kids = p.children.map(r => node(r.id, 'Child', r, `ped-${r.id}`))
    return el('div', { class: 'pedigree' },
      el('div', { class: 'tier two' }, above),
      fork(['father', 'mother'].map((role, i) => [25 + i * 50, p.parents.filter(x => x.role === role)])),
      el('div', { class: 'tier' }, el('div', { class: 'node focus' },
        el('small', {}, 'Selected'), el('span', {}, p.name), el('em', {}, years(p)))),
      kids.length === 4 ? [fork(spread(2).map((x, i) => [x, p.children.filter((_, n) => n % 2 === i)]), true), el('div', { class: 'tier kids-4' }, kids)]
        : kids.length > 4 ? [fork([[50, p.children]], true), el('div', { class: 'tier wrap' }, kids)]
        : kids.length ? [fork(spread(kids.length).map((x, i) => [x, [p.children[i]]]), true), el('div', { class: `tier kids-${kids.length}` }, kids)] : null,
      p.spouses.length ? el('div', { class: 'tier wrap beside' }, p.spouses.map(r => node(r.id, 'Spouse', r, `ped-s-${r.id}`))) : null,
      el('p', { class: 'note' }, 'Choose a name to move the tree. Parents are above, children below. A broad band is confirmed, a thin one probable.'),
      chosen !== K.root ? el('a', { class: 'more', href: `#/pedigree/${K.root}`, 'data-key': 'ped-home' }, 'Back to the start') : null)
  }

  function plainList() {
    const holder = el('div', {})
    const fillList = () => {
      if (holder.childElementCount) return
      const depths = [...new Set(K.lines.map(x => x.generation))].sort((a, b) => a - b)
      for (const depth of depths) {
        const rows = K.lines.filter(x => x.generation === depth).sort((a, b) => a.number - b.number)
        holder.append(el('h3', {}, depth ? `${generationName(depth)}s` : 'Starting person'),
          el('ul', { class: 'columns' }, rows.map(x => el('li', {}, mark(x.weakest), personLink(x.person, `list-${x.number}-${x.person}`),
            depth ? el('small', {}, ` ${x.number % 2 ? 'mother' : 'father'} of ${nameOf(childOf(x))}, ${lineWords(x.weakest)}`) : null))))
      }
    }
    return el('details', { class: 'as-list', 'data-open': 'tree-list', on: { toggle: e => { if (e.target.open) fillList() } } },
      el('summary', { 'data-key': 'as-list' }, 'Read the tree as a list'), holder)
  }

  function childOf(line) {
    const below = K.lines.filter(x => x.number === Math.floor(line.number / 2))
    return (below.find(b => person(b.person).parents.some(p => p.id === line.person)) || below[0] || {}).person
  }

  // One person

  // In the panel beside the tree there is room for four: the birth and the death that stand by the name first, then
  // what else there is, all in the order of the life.
  function panelFacts(p) {
    const all = factsOf(p)
    const named = p.years.map(y => all.find(f => f.event === y.event && (f.claim?.id ?? null) === y.claim))
    const rest = all.filter(f => !p.years.some(y => y.event === f.event)).slice(0, 4 - named.length)
    return all.filter(f => named.includes(f) || rest.includes(f))
  }

  // The sign beside a fact that is not settled, or that was ruled out.
  function factMark(p, f) {
    const rating = f.claim ? f.claim.rating : p.years.find(y => y.event === f.event && !y.claim)?.mark
    if (!rating || ['confirmed', 'probable', 'vouched'].includes(rating)) return null
    return el('span', { class: 'year-mark', role: 'img', 'aria-label': unsettled(rating), title: RATING[rating].word }, mark(rating))
  }

  function factsOf(p) {
    const found = p.facts.map(id => X.claim.get(id)).filter(c => c && !(c.bare && !c.date && !c.place))
    const rows = found.map(c => ({
      claim: c, event: c.event, when: c.date_short, year: +yearOf(c.date_short) || 9999, order: Object.keys(EVENT).indexOf(c.event),
      label: EVENT[c.event] || 'Noted',
      text: [c.date, c.place].filter(Boolean).join(', ') || c.summary,
    }))
    for (const [event, value, when] of [['birth', p.born, p.born_short], ['death', p.died, p.died_short]]) {
      // What was typed has a row of its own where no record speaks of the event, or where it is what the name shows.
      if (value && (!found.some(c => c.event === event) || p.years.some(y => y.event === event && !y.claim))) {
        rows.push({ event, when, year: +yearOf(when) || 9999, order: Object.keys(EVENT).indexOf(event), label: EVENT[event], text: value })
      }
    }
    return rows.sort((a, b) => a.year - b.year || a.order - b.order)
  }

  function personView(id) {
    const p = person(id)
    if (!p) return missing()
    ui.person = id
    const line = X.line.get(id), facts = factsOf(p)
    const about = (X.about.get(id) || []).slice().sort((a, b) =>
      (a.kind === 'fact') - (b.kind === 'fact') || (a.person !== id) - (b.person !== id))
    return [
      el('header', { class: 'head profile-head' },
        el('div', {},
          el('p', { class: 'ribbon' }, sideTag(p), el('span', {}, line ? generationName(line.generation) : outside(p))),
          el('h1', { tabindex: -1 }, p.name),
          el('p', { class: 'years' }, years(p)),
          p.aliases.length ? el('p', { class: 'aliases' }, 'Also written: ', p.aliases.join('; ')) : null),
        el('p', { class: 'head-actions' },
          el('a', { class: 'button', href: `#/radar/${id}`, 'data-key': 'to-radar' }, 'Show in the tree'),
          piece('timeline', 'person', id),
          printButton())),
      el('div', { class: 'split wide' },
        el('section', {}, el('h2', {}, 'Their life'),
          facts.length ? el('ol', { class: 'timeline' }, facts.map((f, i) => el('li', { class: freshClass('', f.claim?.id) },
            el('span', { class: 'when' }, f.when),
            el('div', {}, el('b', {}, f.label), el('p', {}, f.text),
              f.claim ? el('p', { class: 'meta' }, badge(f.claim.rating), f.claim.bare ? null : proofLink(f.claim, `fact-${i}`))
                : el('p', { class: 'meta' }, 'No record attached to this date')))))
            : empty('No dates or places recorded yet.')),
        el('section', {}, el('h2', {}, 'Family'),
          p.parents.length + p.spouses.length + p.siblings.length + p.children.length ? familyRows(p, 'person') : empty('No family recorded yet.'),
          ends(p))),
      piece('stories', 'person', id),
      el('section', { class: 'proofs' }, el('h2', {}, 'The proof'),
        leftOut(p.less || K.claims.some(c => (c.person === id || c.other === id) && lost(c))),
        about.length ? about.map(claim => claimBlock(claim, claim.kind === 'parent' && claim.person === id))
          : K.claims.some(c => c.person === id && c.bare) ? null : empty('Nothing about this person has been claimed yet.')),
    ]
  }

  const unread = claim => claim.rating === 'vouched' ? null : 'No record yet'

  // Where a branch stops above this person, and why.
  function ends(p) {
    const rows = ['father', 'mother'].filter(role => !p.parents.some(x => x.role === role))
      .map(role => [role, X.asked.get(`${p.id}-${role}`) || X.question.get(`${p.id}-${role}`)])
      .filter(([, q]) => q && ['asking', 'blocked'].includes(q.status))
    return rows.length ? el('ul', { class: 'rows ends' }, rows.map(([role, q]) => el('li', {},
      el('a', { href: `#/question/${q.id}`, 'data-key': `end-${role}` },
        el('span', { class: 'title' }, role === 'father' ? 'Father not recorded' : 'Mother not recorded'),
        el('span', { class: 'meta' }, q.reason))))) : null
  }

  function claimBlock(claim, open) {
    const records = recordsOf(claim).size
    return el('article', { class: freshClass('claim', claim.id) },
      el('p', { class: 'meta' }, badge(claim.rating), records ? count(records, 'separate record') : unread(claim)),
      el('h3', {}, conclusion(claim)),
      claim.reason ? el('p', { class: 'why' }, claim.reason) : null,
      claim.evidence.some(r => r.says) ? el('details', { 'data-open': `ev-${claim.id}`, open },
        el('summary', { 'data-key': `sum-${claim.id}` }, 'Show what the records say'),
        witnesses(claim.evidence, claim.id, claim.rating === 'rejected')) : null,
      proofLink(claim, `block-${claim.id}`, 'Open the full proof'))
  }

  // Proof

  // What each reading did. On a link that was ruled out, the headline says "not", so the words turn round.
  const STANCE = { contradicts: 'Speaks against', context: 'Background' }
  const RULED = { contradicts: 'Rules it out', supports: 'Spoke for it', context: 'Background' }

  // A reading with no words and no name of a record has nothing to show.
  const shown = r => r.says || X.source.get(r.source)?.citation

  // A reading can also hold remarks by whoever read the record. Square brackets are the sign for one, except inside a
  // word ("Sam[ue]l"). A round bracket mostly belongs to the record, as in "(née Colby)", and nothing marks the others.
  // So it is taken for a remark only at the end, and only if it reads like a sentence about the record. If in doubt,
  // the words stay in the quotation.
  const BRACKET = /(?<!\S)(\[[^\][]*\])([;,:.]*)|(\([^()]*\))(?=[\s.]*$)/g
  const isRemark = text => text[0] === '[' ||
    ((text.match(/(?<![\p{L}\d])\p{Ll}+/gu) || []).length > 2 && /\b(is|are|no|not|this|says|gives|may|must|would)\b/.test(text))

  // The words of a record, between quotation marks, and beside them what a reader of it remarked.
  function quote(says) {
    const parts = []
    let at = 0
    const add = node => parts.push(parts.length ? ' ' : null, node)
    const words = text => /[\p{L}\d]/u.test(text) && add(el('q', {}, text.trim()))
    for (const { 0: all, 1: square, 2: stop, 3: round, index } of says.matchAll(BRACKET)) {
      if (!isRemark(all)) continue
      words(says.slice(at, index))
      add(el('span', { class: 'remark' }, square || round))
      at = index + all.length
      if (stop && says.slice(at).trim()) parts.push(stop)  // what parts the words goes on parting them
    }
    words(says.slice(at))
    return el('blockquote', {}, parts)
  }

  function witnesses(readings, key, rejected) {
    const groups = new Map()
    for (const reading of readings) {
      const source = X.source.get(reading.source)
      const record = source ? source.record : reading.source
      if (!groups.has(record)) groups.set(record, [])
      groups.get(record).push(reading)
    }
    return el('ol', { class: 'witnesses' }, [...groups].map(([record, rows]) => {
      const original = X.source.get(record)
      const used = new Set(rows.map(r => r.source))
      const copies = used.size - (used.has(record) ? 1 : 0)
      return el('li', { class: 'witness' },
        el('h3', {}, original ? named(original) : rows[0].source),
        copies ? el('p', { class: 'copies' },
          used.has(record)
            ? `Also read in ${count(copies, 'copy', 'copies')}. A copy says nothing new, so all of this is one record.`
            : 'Read only through a copy of this record.') : null,
        rows.map((reading, i) => {
          const source = X.source.get(reading.source)
          return el('figure', { class: `reading ${reading.stance}` },
            reading.says ? quote(reading.says) : null,
            el('figcaption', {},
              el('span', { class: 'access' }, ACCESS[reading.access] || reading.access),
              reading.where ? el('span', {}, reading.where) : null,
              (rejected ? RULED : STANCE)[reading.stance]
                ? el('span', { class: reading.stance === (rejected ? 'supports' : 'contradicts') ? 'against' : null },
                  (rejected ? RULED : STANCE)[reading.stance])
                : null,
              source && reading.source !== record ? el('span', {}, `in ${named(source)}`) : null,
              source ? links(source) : null))
        }))
    }))
  }

  function chain(claim) {
    const end = K.lines.find(x => x.claim === claim.id)
    if (!end) return null
    const path = [end]
    while (path[0].generation) {
      const child = childOf(path[0])
      const below = K.lines.find(x => x.number === Math.floor(path[0].number / 2) && x.person === child)
      if (!below) break
      path.unshift(below)
    }
    return el('nav', { class: 'chain', 'aria-label': 'How this link connects to the starting person' },
      el('ol', {}, path.map((x, i) => el('li', { class: x.claim === claim.id ? 'this' : null },
        i ? el('a', {
          class: 'hop', href: `#/proof/${x.claim}`, 'data-key': `hop-${i}`,
          'aria-label': `Link: ${RATING[x.rating].word.toLowerCase()}`, 'aria-current': x.claim === claim.id ? 'true' : null,
        }, mark(x.rating)) : null,
        personLink(x.person, `chain-${i}`)))))
  }

  function rivals(claim) {
    return K.claims.filter(c => !c.bare && c.id !== claim.id && c.person === claim.person && c.kind === claim.kind &&
      (claim.kind === 'parent' ? c.role === claim.role : claim.kind === 'fact' ? c.event === claim.event && claim.event !== '' : false))
  }

  // A record as a small page. One that speaks against is struck through.
  const sheet = agrees => svg('svg', { class: agrees ? 'yes' : 'no', viewBox: '0 0 22 26' }, svg('path', {
    'fill-rule': 'evenodd',
    d: agrees ? 'M2 0H20V26H2ZM6 7V9H16V7ZM6 12V14H16V12ZM6 17V19H12V17Z'
      : 'M2 0H20V5.4L17.6 7.3V2.4H4.4V17.6L2 19.4ZM20 9.8V26H2V23.8L4.4 22V23.6H17.6V11.7ZM0 19.6 22 2.6V5.8L0 22.8Z',
  }))

  // The link as wide as the page: a bar from each of the two people, and what holds them.
  const span = rating => el('div', { class: `span ${rating}`, 'aria-hidden': 'true' }, el('i', { class: 'one' }), el('i', { class: 'two' }),
    SIGN[rating].said ? speech() : rating === 'uncertain' ? null : el('i', { class: 'on' }))

  // Above a proof while a reviewer's objection to it waits for an answer: what is said below may not hold.
  function sentBack(claim) {
    const q = K.questions.find(x => x.sent_back && x.claims.includes(claim.id) && ['ready', 'active', 'waiting'].includes(x.status))
    if (!q) return null
    const { by, note } = q.sent_back
    const start = (/^[\s\S]{1,200}[.!?](?=\s|$)/.exec(note) || [note])[0], rest = note.slice(start.length).trim()
    return el('section', { class: 'sent-back' },
      el('h2', {}, mark('uncertain'), el('span', {}, 'Sent back by ', who('a reviewer', by))),
      el('p', {}, 'The work on ', el('a', { href: `#/question/${q.id}`, 'data-key': 'sent-back' }, 'this question'),
        ' was not accepted, and nobody has answered yet. What is said below may change.'),
      el('p', {}, el('q', {}, start)),
      rest ? el('details', { 'data-open': 'sent-back' },
        el('summary', { 'data-key': 'sum-sent-back' }, 'The rest of what the reviewer wrote'), el('p', {}, rest)) : null)
  }

  function proof(id) {
    const claim = X.claim.get(id)
    if (!claim || claim.bare) return missing()
    const of = stance => claim.evidence.filter(r => r.stance === stance)
    const rejected = claim.rating === 'rejected', vouched = claim.rating === 'vouched'
    const yes = recordsIn(of('supports')), no = recordsIn(of('contradicts'))
    const [agreeing, differing] = rejected ? [no, yes] : [yes, no]
    const verb = rejected ? ['rules it out', 'rule it out'] : ['supports it', 'support it']
    const nothing = rejected ? 'No record read here speaks against it directly' : 'No record supports it yet'
    const counted = differing.size
      ? rejected ? `, ${differing.size} spoke for it.` : `, ${differing.size} ${differing.size === 1 ? 'speaks' : 'speak'} against.`
      : '.'
    const summary = conclusion(claim)
    const others = rivals(claim)
    const tally = vouched && !yes.size && !no.size ? null : el('div', { class: 'tally' },
      el('span', { class: 'weights', 'aria-hidden': 'true' },
        [...agreeing].map(() => sheet(true)), [...differing].map(() => sheet(false))),
      el('p', {}, agreeing.size ? `${count(agreeing.size, 'separate record')} ${verb[agreeing.size === 1 ? 0 : 1]}` : nothing, counted))
    const section = (title, rows) => rows.some(shown)
      ? el('section', {}, el('h2', {}, title), witnesses(rows.filter(shown), claim.id, rejected)) : null
    const read = rejected
      ? [section('What rules it out', of('contradicts')), section('What had spoken for it', of('supports'))]
      : [section('What the records say', of('supports')), section('What speaks against it', of('contradicts'))]
    const checked = () => {
      if (vouched) return el('p', {}, 'Only the family can say this, so there is nothing for a second agent to check.')
      if (!claim.review) return el('p', {}, 'No second agent has checked this yet.')
      return el('p', {},
        K.share || !claim.review.reviewer ? 'A second agent' : who('A reviewer', claim.review.reviewer),
        ` checked this on ${day(claim.review.date)}. The program refuses an approval under the researcher’s name.`)
    }
    return [
      el('p', { class: 'crumbs' }, personLink(claim.person, 'crumb'), ' / Proof'),
      chain(claim),
      el('article', { class: 'proof' },
        sentBack(claim),
        el('header', { class: freshClass('verdict', claim.id) },
          el('p', { class: `stamp r-${claim.rating}` }, mark(claim.rating), el('span', {}, RATING[claim.rating].word)),
          el('h1', { tabindex: -1, class: summary.length > 90 ? 'long' : null }, summary),
          el('p', { class: 'means' }, RATING[claim.rating].means),
          claim.reason ? el('p', { class: 'why' }, claim.reason) : null,
          tally,
          leftOut(lost(claim)),
          span(claim.rating)),
        el('div', { class: 'split wide' },
          el('div', {},
            read,
            section('Also read', of('context')),
            claim.evidence.length || vouched ? null : empty('No record has been read for this yet.')),
          el('aside', {},
            el('section', { class: 'side-note' }, el('h2', {}, 'Checked by', banded(claim) ? mark('confirmed', ' checked') : null), checked()),
            claim.kind === 'parent' || others.length ? el('section', { class: 'side-note' },
              el('h2', {}, claim.kind === 'parent' ? 'Who else was considered' : 'Other accounts'),
              others.length ? el('ul', { class: 'rows' }, others.map(o => el('li', {},
                el('a', { href: `#/proof/${o.id}`, 'data-key': `rival-${o.id}` },
                  el('span', { class: 'title' }, o.kind === 'parent' ? nameOf(o.other) : o.summary),
                  el('span', { class: 'meta' }, badge(o.rating))),
                o.reason ? el('p', {}, o.reason) : null)))
                : el('p', {}, ended(`Nobody else is recorded as the ${claim.role} of ${nameOf(claim.person)}`))) : null,
            printButton()))),
    ]
  }

  const printButton = () => el('button', { type: 'button', class: 'button', 'data-key': 'print', on: { click: () => print() } }, 'Print')

  // People and sources

  function field(label, control) {
    return el('label', { class: 'field' }, el('span', {}, label), control)
  }

  function picker(state, key, label, options, redraw, name) {
    return field(label, el('select', {
      'data-key': `${name}-${key}`,
      on: { change: e => { state[key] = e.target.value; redraw() } },
    }, options.map(([value, text]) => el('option', { value, selected: state[key] === value }, text))))
  }

  function table(name, rows, draw, nothing) {
    const holder = el('div', { class: 'list' })
    const total = el('p', { class: 'result', role: 'status' })
    let watcher = null
    const redraw = () => {
      const found = rows()
      watcher?.disconnect()
      holder.replaceChildren()
      total.textContent = found.length ? '' : nothing
      let at = 0
      const list = el('ul', { class: 'rows' })
      const more = el('button', { type: 'button', class: 'button', 'data-key': `${name}-more`, on: { click: () => add() } }, 'Show more')
      const add = () => {
        list.append(...found.slice(at, at + PAGE).flatMap(draw))
        at += PAGE
        total.textContent = found.length ? `${found.length.toLocaleString('en')} shown` : nothing
        if (at >= found.length) more.remove()
      }
      holder.append(list, more)
      add()
      if (at < found.length) {
        watcher = new IntersectionObserver(seen => { if (seen.some(x => x.isIntersecting) && at < found.length) add() }, { rootMargin: '600px' })
        watcher.observe(more)
      }
    }
    return { holder, total, redraw }
  }

  function seekBox(state, name, redraw) {
    return field('Filter', el('input', {
      type: 'search', 'data-key': `${name}-words`, value: state.words, autocomplete: 'off',
      on: { input: e => { state.words = e.target.value; redraw() } },
    }))
  }

  const has = (haystack, words) => fold(words).split(' ').every(w => haystack.includes(w))

  // "From the family" is offered only where the tree has such a link.
  const shownRatings = used => ['confirmed', 'probable', 'vouched', 'uncertain', 'family'].filter(r => r !== 'vouched' || used.includes(r))

  function people() {
    const state = ui.people
    const rating = p => X.line.get(p.id)?.weakest || (p.id === K.root ? 'start' : 'none')
    const info = new Map(K.people.map(p => [p.id, {
      records: new Set((X.about.get(p.id) || []).flatMap(c => [...recordsOf(c)])).size,
      born: +yearOf(p.years.find(y => y.event === 'birth')?.date) || 9999,
    }]))
    const sorts = {
      name: (a, b) => a.name.localeCompare(b.name),
      born: (a, b) => info.get(a.id).born - info.get(b.id).born || a.name.localeCompare(b.name),
      near: (a, b) => (a.generation ?? 99) - (b.generation ?? 99) || a.name.localeCompare(b.name),
      records: (a, b) => info.get(b.id).records - info.get(a.id).records || a.name.localeCompare(b.name),
    }
    const view = table('people', () => K.people.filter(p =>
      (state.side === 'all' || String(p.branch) === state.side) &&
      (state.rating === 'all' || rating(p) === state.rating) &&
      (!state.words || has(X.words.get(p.id), state.words))).sort(sorts[state.sort]),
    p => el('li', { class: freshClass('', p.id) }, el('a', { class: 'row person-row', href: `#/person/${p.id}`, 'data-key': `row-${p.id}` },
      el('span', { class: 'title' }, p.name),
      el('span', { class: 'years' }, years(p)),
      el('span', { class: 'side' }, p.branch ? sideName(p.branch) : ''),
      el('span', { class: 'meta' }, X.line.get(p.id)?.weakest ? badge(X.line.get(p.id).weakest) : outside(p)),
      el('span', { class: 'meta' }, count(info.get(p.id).records, 'record')))),
    'Nobody matches. Try fewer letters or clear the choices.')
    view.redraw()
    return [
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'People'), el('p', { class: 'aside' }, count(K.people.length, 'person', 'people'))),
      el('div', { class: 'tools' },
        seekBox(state, 'people', view.redraw),
        picker(state, 'side', 'Side', [['all', 'All sides'], ...[1, 2, 3, 4].map(n => [String(n), sideName(n)])], view.redraw, 'people'),
        picker(state, 'rating', 'How sure', [['all', 'Any'], ...shownRatings(K.lines.map(x => x.weakest)).map(r => [r, RATING[r].word])], view.redraw, 'people'),
        picker(state, 'sort', 'Sort by', [['name', 'Name'], ['born', 'Year of birth'], ['near', 'Nearest first'], ['records', 'Most records']], view.redraw, 'people')),
      view.total, view.holder,
    ]
  }

  // How many relationships a source stands behind, and what else rests on it.
  function supports(s) {
    const claims = s.claims.map(id => X.claim.get(id)).filter(Boolean)
    const links = claims.filter(c => c.kind !== 'fact')
    const facts = claims.length - links.length
    const out = links.filter(c => c.rating === 'rejected').length
    const unsettled = links.filter(c => c.rating === 'uncertain').length
    const held = links.length - out - unsettled
    return {
      held,
      words: [
        held ? `Supports ${count(held, 'link')}` : 'Supports no link',
        out ? `rules out ${out}` : '',
        unsettled ? `${unsettled} not settled` : '',
        facts ? count(facts, 'other fact') : '',
      ].filter(Boolean).join(' · '),
    }
  }

  function sources(chosen) {
    const state = ui.sources
    const words = new Map(K.sources.map(s => [s.id, fold(s.citation)]))
    const stands = new Map(K.sources.map(s => [s.id, supports(s)]))
    const kinds = RECORDS.filter(kind => K.sources.some(s => s.kind === kind))
    if (!kinds.includes(state.kind)) state.kind = 'all'
    const copies = new Map()
    for (const s of K.sources) if (s.record !== s.id) copies.set(s.record, (copies.get(s.record) || 0) + 1)
    const sorts = {
      used: (a, b) => stands.get(b.id).held - stands.get(a.id).held || b.claims.length - a.claims.length ||
        a.citation.localeCompare(b.citation),
      name: (a, b) => a.citation.localeCompare(b.citation, 'en', { numeric: true }),
    }
    const card = (s, open) => {
      const original = s.record !== s.id ? X.source.get(s.record) : null
      const storied = piece('stories', 'source', s.id)
      return el('li', {}, el('details', { class: 'source', 'data-open': open ? 'picked' : `src-${s.id}`, open },
        el('summary', { 'data-key': open ? 'picked' : `src-${s.id}` },
          el('span', { class: 'title' }, named(s)),
          el('span', { class: 'meta' },
            original ? 'A copy · '
              : copies.has(s.id) ? `Also in ${count(copies.get(s.id), 'copy', 'copies')} · ` : '',
            stands.get(s.id).words)),
        el('div', { class: 'inside' },
          original ? el('p', {}, 'Copied from ', el('a', { href: `#/source/${original.id}`, 'data-key': `orig-${s.id}` }, named(original))) : null,
          links(s),
          s.claims.length ? el('ul', { class: 'plain' }, s.claims.map(id => X.claim.get(id)).filter(c => c && !c.bare).slice(0, 20).map(c =>
            el('li', {}, mark(c.rating), el('a', { href: `#/proof/${c.id}`, 'data-key': `sc-${s.id}-${c.id}` }, conclusion(c)))))
            : storied ? null : el('p', {}, 'Nothing rests on this source yet.'),
          storied)))
    }
    // Found sources come kind by kind, with a heading above the first of each.
    const heads = new Map()
    const found = () => {
      const rows = K.sources.filter(s => (state.kind === 'all' || s.kind === state.kind) &&
        (!state.words || has(words.get(s.id), state.words)))
        .sort((a, b) => RECORDS.indexOf(a.kind) - RECORDS.indexOf(b.kind) || sorts[state.sort](a, b))
      heads.clear()
      rows.forEach((s, i) => {
        if (i === 0 || rows[i - 1].kind !== s.kind) heads.set(s.id, rows.filter(x => x.kind === s.kind).length)
      })
      return rows
    }
    const draw = s => [
      heads.has(s.id)
        ? el('li', { class: 'group' }, el('h2', { class: 'kind' }, s.kind, el('span', { class: 'n' }, heads.get(s.id))))
        : null,
      card(s),
    ].filter(Boolean)
    const view = table('sources', found, draw,
      K.sources.length ? 'No source matches. Try fewer letters or clear the filter.'
        : 'No sources yet. Each record your agent reads will be listed here.')
    const filtered = () => Boolean(state.words) || state.kind !== 'all'
    const redraw = () => {
      clear.hidden = !filtered()
      view.redraw()
    }
    const box = seekBox(state, 'sources', redraw)
    const kindBox = picker(state, 'kind', 'Kind', [['all', 'All kinds'], ...kinds.map(k => [k, k])], redraw, 'sources')
    const reset = () => {
      state.words = ''
      state.kind = 'all'
      box.querySelector('input').value = ''
      kindBox.querySelector('select').value = 'all'
      redraw()
      box.querySelector('input').focus()
    }
    const clear = el('button',
      { type: 'button', class: 'button clear', 'data-key': 'sources-clear', on: { click: reset } }, 'Clear filter')
    redraw()
    const picked = X.source.get(chosen)
    const places = K.sources.filter(s => s.picture).length
    return [
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'Sources'),
        el('p', { class: 'aside' }, listed([count(K.counts.sources, 'source'), count(K.counts.records, 'separate record'),
          ...places ? [count(places, 'picture of a place', 'pictures of places')] : []]))),
      picked ? el('section', { class: 'picked' }, el('h2', {}, 'The source you opened'), el('ul', { class: 'rows' }, card(picked, true))) : null,
      el('div', { class: 'tools' }, box, kindBox,
        picker(state, 'sort', 'Sort by', [['used', 'Most links'], ['name', 'Name']], redraw, 'sources'), clear),
      leftOut(true),
      view.total, view.holder,
    ]
  }

  // Research

  const openNeeds = () => K.needs.filter(n => !['done', 'skipped', 'skip'].includes(n.status))

  function needSteps(need) {
    const site = need.url.startsWith('https://')
      ? el('a', { href: need.url, target: '_blank', rel: 'noopener noreferrer', 'data-key': `need-url-${need.id}` }, need.url) : null
    const save = need.save_as ? el('span', {}, 'Save it in your case folder as ', el('code', {}, need.save_as), '.') : null
    const done = el('span', {}, 'Tell your agent: ', el('q', {}, `need ${need.id} is done`), '.')
    if (need.kind === 'ask') return [el('span', {}, 'Ask: ', need.what), el('span', {}, 'Tell your agent the answer, or that nobody knows.')]
    if (need.kind === 'decide') return [el('span', {}, 'Decide: ', need.what), el('span', {}, 'Tell your agent what you chose.')]
    const first = need.kind === 'order'
      ? el('span', {}, 'Order the record', need.cost ? ` (${need.cost})` : '', site ? [' from ', site] : '', '.')
      : site ? el('span', {}, 'Open ', site) : null
    return [first, el('span', {}, 'Look for: ', need.what), save, done].filter(Boolean)
  }

  function needCard(need) {
    const titles = { open: 'Open a page', order: 'Order a record', ask: 'Ask a relative', decide: 'Make a choice' }
    const question = X.question.get(need.question)
    return el('article', { class: freshClass('need', `need-${need.id}`) },
      el('h3', {}, titles[need.kind] || 'Something for you'),
      need.why ? el('p', {}, need.why) : null,
      el('ol', {}, needSteps(need).map(step => el('li', {}, step))),
      question ? el('p', { class: 'meta' }, 'For: ', el('a', { href: `#/question/${question.id}`, 'data-key': `need-q-${need.id}` }, question.title)) : null)
  }

  function why(q) {
    const parts = []
    if (q.lines > 1) parts.push(`${q.lines} lines of the tree wait on it`)
    else if (q.lines === 1) parts.push('One line of the tree waits on it')
    const left = q.checklist.filter(r => ['untried', 'partial', 'index-only'].includes(r.status))
    if (left.length) parts.push(`next: ${left[0].name.toLowerCase()}${left.length > 1 ? `, then ${left.length - 1} more` : ''}`)
    return parts.join(' · ')
  }

  function questionRow(q, note) {
    return el('li', { class: freshClass('', q.id) }, el('a', { class: 'question', href: `#/question/${q.id}`, 'data-key': `q-${q.id}` },
      el('span', { class: 'title' }, q.title),
      note ? el('span', { class: 'note' }, note) : null))
  }

  function questionList(name, title, rows, note, nothing) {
    const shown = ui.research[name] ? rows : rows.slice(0, 8)
    return el('section', {}, el('h2', {}, title, rows.length ? el('span', { class: 'n' }, rows.length) : null),
      rows.length ? el('ul', { class: 'rows' }, shown.map(q => questionRow(q, note(q)))) : empty(nothing),
      rows.length > shown.length ? el('button', { type: 'button', class: 'button', 'data-key': `all-${name}`, on: { click: () => { ui.research[name] = true; render(true) } } }, `Show all ${rows.length}`) : null)
  }

  // What makes "not found" count: something in the same place that could be read. Where nothing could, what else was tried.
  const known = s => `${['blocked', 'unreadable'].includes(s.result) ? 'Also tried' : 'An entry that could be read there'}: ${ended(s.check)}`

  function searchRow(s, where) {
    return el('li', { class: `search ${s.result}` },
      el('p', { class: 'meta' }, el('b', {}, RESULT[s.result] || 'Searched'), el('span', {}, day(s.date)),
        s.read ? el('span', {}, `read: ${s.read}`) : null),
      el('p', { class: 'title' }, s.scope || s.query),
      s.finding ? el('p', {}, s.finding) : null,
      s.check ? el('p', { class: 'known' }, known(s)) : null,
      where && X.question.has(s.question) ? el('a', { class: 'more', href: `#/question/${s.question}`, 'data-key': `s-${s.id}` }, X.question.get(s.question).title) : null)
  }

  // The search log narrowed to one result, at #/research/RESULT: where a count of searches leads.
  function searchLog(result) {
    const view = table('searches', () => K.searches.filter(s => s.result === result).reverse(), s => searchRow(s, true), 'No search ended this way.')
    view.redraw()
    return [
      el('p', { class: 'crumbs' }, el('a', { href: '#/research', 'data-key': 'crumb' }, 'Research'), ' / Searches'),
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, `Searches: ${RESULT[result].toLowerCase()}`)),
      view.total, el('div', { class: 'searches' }, view.holder),
    ]
  }

  // What came of each piece of work, newest first. Steps on the way to an answer are left out.
  // A story's step carries its number where a question's stands, so stories.js tells it.
  const storyStep = a => a.action.startsWith('story-') ? views.get('stories')?.step(a) : null

  function outcomes() {
    const answered = new Set()
    return K.activity.filter(a => {
      if (a.action === 'accept') return !answered.has(a.question) && Boolean(answered.add(a.question))
      if (a.action === 'release') return !answered.has(a.question)
      return a.action === 'return' || a.action === 'reopen' || Boolean(storyStep(a))
    })
  }

  function story(a) {
    const q = X.question.get(a.question)
    const key = `act-${a.at}-${a.question}-${a.action}`
    const asked = ['“', q ? el('a', { href: `#/question/${a.question}`, 'data-key': key }, a.title) : a.title, '”']
    if (a.action === 'return') return el('p', {}, who('A reviewer', a.by), ' sent ', asked, ' back: ', ended(a.note))
    if (a.action === 'release') {
      return el('p', {}, who('A researcher', a.by), ' put down ', asked, ' unfinished: ', ended(a.note))
    }
    if (a.action === 'reopen') return el('p', {}, asked, ' was opened again.')
    const claims = (q ? q.claims : []).map(id => X.claim.get(id)).filter(c => c?.review) // only what was checked
    if (!claims.length) return [el('p', {}, 'Nothing was found to answer ', asked),
      el('p', { class: 'by' }, who('A reviewer', a.by), ' checked the searches.')]
    return [
      claims.map(c => el('p', {},
        el('a', { href: `#/proof/${c.id}`, 'data-key': `told-${a.at}-${c.id}` }, conclusion(c)), ' ', badge(c.rating))),
      el('p', { class: 'by' }, who('A reviewer', a.by), ` checked ${claims.length > 1 ? 'these' : 'this'}.`),
    ]
  }

  const listed = words => words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words[0]

  function research() {
    const of = states => K.questions.filter(q => states.includes(q.status))
    const needs = openNeeds()
    const working = of(WORKING), next = of(['ready']), asking = of(['asking']), stopped = of(['blocked', 'probable']), done = of(['done'])
    const idle = [!needs.length && 'nothing is waiting for you', !working.length && 'no agent is searching',
      !next.length && 'nothing is queued'].filter(Boolean)
    const quiet = asking.length ? 'your agent is still asking you the first questions' : idle.length ? listed(idle) : ''
    const recent = K.searches.slice().reverse()
    const shown = ui.research.searches ? recent.slice(0, 200) : recent.slice(0, 6)
    const told = outcomes().slice(0, 12)
    const open = openCounts(' · ')
    return [
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'Research'),
        el('p', { class: 'aside' }, open, open.length ? ' · ' : '',
          `${count(K.searches.length, 'search', 'searches')} logged`)),
      quiet ? el('p', { class: 'quiet' }, `${quiet[0].toUpperCase()}${quiet.slice(1)}.`) : null,
      needs.length ? el('section', { class: 'waiting' },
        el('h2', {}, 'Needs you', el('span', { class: 'n' }, needs.length)),
        el('div', { class: 'needs' }, needs.map(needCard))) : null,
      working.length ? questionList('now', 'Working now', working,
        q => q.status === 'active' ? [who('A researcher', q.owner), ' is searching'] : STATUS[q.status]) : null,
      next.length ? questionList('next', 'Up next', next, why) : null,
      asking.length ? questionList('asking', 'Still to ask you about', asking, () => null) : null,
      stopped.length
        ? el('div', { id: 'stopped' }, ['blocked', 'probable'].map(state => of([state]).length
          ? questionList(state, STATUS[state], of([state]), q => q.reason) : null))
        : null,
      el('section', {}, el('h2', {}, 'Recent searches'),
        recent.length ? el('ul', { class: 'rows searches' }, shown.map(s => searchRow(s, true))) : empty('No searches yet.'),
        recent.length > shown.length && !ui.research.searches ? el('button', { type: 'button', class: 'button', 'data-key': 'all-searches', on: { click: () => { ui.research.searches = true; render(true) } } }, 'Show more searches') : null),
      told.length ? el('section', {}, el('h2', {}, 'What the agents did'),
        el('ul', { class: 'activity' }, told.map(a => el('li', {},
          el('time', {}, new Date(a.at * 1000).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })),
          el('div', {}, storyStep(a) || story(a)))))) : null,
      done.length ? el('details', { class: 'done-list', 'data-open': 'done' }, el('summary', { 'data-key': 'done' }, `${count(done.length, 'finished question')}`),
        el('ul', { class: 'rows' }, done.map(q => questionRow(q, q.reason)))) : null,
    ]
  }

  // A question that ended without an answer is told as what was looked at and what would change that.
  function question(id) {
    const q = X.question.get(id)
    if (!q) return missing()
    const closed = q.status === 'done' || q.status === 'stale'  // nothing here is work any more
    const over = ['blocked', 'probable'].includes(q.status) || (q.status === 'done' && !q.claims.length)
    const searches = ids => Array.isArray(ids) ? ids.map(x => X.search.get(x)).filter(Boolean) : []
    const looked = r => Array.isArray(r.searches) && r.searches.length > 0
    const unread = r => closed && !looked(r) && ['untried', 'blocked'].includes(r.status)
    const state = r => unread(r) ? 'Not tried' : r.status === 'untried' && looked(r) ? 'Searched, not settled' : ROW[r.status] || r.status
    const row = r => el('li', { class: `check ${r.status}` },
      el('p', { class: 'name' }, el('b', {}, r.name), el('span', { class: 'state' }, state(r))),
      r.tip && !closed && !TRIED.includes(r.status) ? el('p', { class: 'tip' }, r.tip) : null,
      searches(r.searches).length ? el('ul', { class: 'rows searches' }, searches(r.searches).map(s => searchRow(s))) : null)
    const rows = states => q.checklist.filter(r => states.includes(r.status) && !unread(r))
    const section = (title, found) => found.length
      ? el('section', {}, el('h2', {}, title, el('span', { class: 'n' }, found.length)),
        el('ul', { class: 'checklist' }, found.map(row)))
      : null
    const group = (title, states) => section(title, rows(states))
    const done = closed ? q.checklist.filter(r => !unread(r))
      : rows([...TRIED, 'index-only'])  // on a stopped question, an index read is not still to do
    const shownRows = new Set(q.checklist.flatMap(r => Array.isArray(r.searches) ? r.searches : []))
    const mine = K.searches.filter(s => s.question === q.id)
    const other = mine.filter(s => !shownRows.has(s.id))
    const extra = other.length ? el('ul', { class: 'rows searches' }, other.map(s => searchRow(s))) : null
    const leads = [...new Map(mine.filter(s => s.next).map(s => [fold(s.next), s.next])).values()]
    const candidates = q.claims.map(c => X.claim.get(c)).filter(Boolean)
    const asks = openNeeds().filter(n => n.question === q.id)
    const needsYou = asks.length
      ? el('section', {}, el('h2', {}, 'Needs you'), el('div', { class: 'needs' }, asks.map(needCard)))
      : null
    const openers = leads.length ? leads : ['Something new to go on, such as a name, a place or a year']
    const body = q.family ? [
      needsYou,
      el('section', { class: 'finding' }, el('h2', {}, 'What would open it'),
        el('p', {}, 'Tell your agent what the family knows. It is kept as the family’s word.')),
      extra,
    ] : over ? [
      needsYou,
      el('section', { class: 'finding' }, el('h2', {}, 'What might open it again'),
        el('ul', {}, openers.map(t => el('li', {}, t))),
        el('p', { class: 'note' }, 'Tell your agent when you have something new, and it will look again.')),
      el('section', {}, el('h2', {}, 'What was searched'),
        done.length ? el('ul', { class: 'checklist' }, done.map(row)) : null,
        extra,
        !done.length && !other.length ? empty('Nothing read so far said where to look.') : null),
      closed ? section('Not tried', q.checklist.filter(unread)) : group('Left to try', ['untried', 'partial']),
    ] : [
      needsYou,
      closed ? null : group('Left to try', ['untried', 'partial', 'index-only']),
      group('Found', ['found']),
      group('Tried, without an answer', ['absent', 'unreadable', 'blocked', ...(closed ? ['untried', 'partial', 'index-only'] : [])]),
      extra ? el('section', {}, el('h2', {}, q.checklist.length ? 'Other searches' : 'Searches'), extra) : null,
      section('Not tried', q.checklist.filter(unread)),
      !q.checklist.length && !other.length ? empty('Nothing has been searched for this yet.') : null,
    ]
    return [
      el('p', { class: 'crumbs' }, el('a', { href: '#/research', 'data-key': 'crumb' }, 'Research'), ' / Question'),
      el('header', { class: 'head question-head' }, el('div', {},
        el('p', { class: 'ribbon' }, el('span', { class: `pill ${q.status}` }, STATUS[q.status] || q.status)),
        el('h1', { tabindex: -1 }, q.title),
        q.reason ? el('p', { class: 'why' }, q.reason) : null,
        person(q.person) ? el('p', {}, 'About ', personLink(q.person, 'q-person')) : null)),
      el('div', { class: 'split wide' },
        el('div', {}, body),
        q.family ? null : el('aside', {}, el('section', { class: 'side-note' }, el('h2', {}, 'Who it could be'),
          candidates.length ? el('ul', { class: 'rows' }, candidates.map(c => el('li', {},
            el('a', { href: `#/proof/${c.id}`, 'data-key': `cand-${c.id}` },
              el('span', { class: 'title' }, c.kind === 'parent' ? nameOf(c.other) : c.summary),
              el('span', { class: 'meta' }, badge(c.rating),
                // With both parents under one question, each name says which it would be.
                q.covers.length > 1 && c.kind === 'parent'
                  ? el('span', {}, c.role === 'father' ? 'Father' : 'Mother') : null)))))
            : el('p', {}, 'Nobody has been put forward yet.')))),
    ]
  }

  const missing = () => [el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'Not in this tree')),
    empty('That page may have been renamed. ', el('a', { href: '#/' }, 'Go to the home page'), '.')]

  // Search

  function hits(words) {
    const wantedWords = fold(words)
    if (!wantedWords) return []
    const take = (rows, text, make) => {
      const found = []
      for (const row of rows) {
        if (has(text(row), wantedWords)) found.push(make(row))
        if (found.length === 8) break
      }
      return found
    }
    return [
      ['People', take(K.people, p => X.words.get(p.id), p => [`#/person/${p.id}`, p.name, years(p)])],
      ['Stories', take(piece('stories', 'names') || [], ([, title]) => fold(title), row => row)],
      ['Sources', take(K.sources.filter(s => s.citation), s => fold(s.citation), s => [`#/source/${s.id}`, s.citation, s.record === s.id ? 'Original' : 'Copy'])],
      ['Questions', take(K.questions, q => fold(q.title), q => [`#/question/${q.id}`, q.title, STATUS[q.status]])],
    ].filter(([, rows]) => rows.length)
  }

  function finder() {
    const box = byId('finder'), input = byId('finder-words'), list = byId('finder-hits')
    let active = 0
    const options = () => [...list.querySelectorAll('[role=option]')]
    const point = to => {
      const all = options()
      if (!all.length) return input.removeAttribute('aria-activedescendant')
      active = (to + all.length) % all.length
      all.forEach((o, i) => o.setAttribute('aria-selected', String(i === active)))
      input.setAttribute('aria-activedescendant', all[active].id)
      all[active].scrollIntoView({ block: 'nearest' })
    }
    const show = () => {
      let n = 0
      const groups = hits(input.value)
      list.replaceChildren(...groups.map(([title, rows]) => el('div', { role: 'group', 'aria-label': title },
        el('p', { 'aria-hidden': 'true' }, title),
        rows.map(([href, name, note]) => el('a', { role: 'option', id: `hit-${n++}`, href, tabindex: -1, on: { click: () => box.close() } },
          el('span', {}, name), el('small', {}, note))))))
      if (input.value && !groups.length) list.replaceChildren(el('p', { class: 'empty' }, 'Nothing matches that.'))
      point(0)
    }
    const open = () => {
      if (box.open) return
      box.showModal()
      input.value = ''
      show()
      input.focus()
    }
    input.addEventListener('input', show)
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        point(active + (e.key === 'ArrowDown' ? 1 : -1))
      } else if (e.key === 'Enter') {
        e.preventDefault()
        options()[active]?.click()
      } else if (e.key === 'Escape') {
        e.preventDefault()
        box.close()
      }
    })
    box.addEventListener('click', e => { if (e.target === box) box.close() })
    byId('seek').addEventListener('click', open)
    addEventListener('keydown', e => {
      const typing = /^(input|textarea|select)$/i.test(document.activeElement?.tagName || '')
      if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') || (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey)) {
        e.preventDefault()
        open()
      }
    })
  }

  // The newer pages, each in a file of its own

  // timeline.js, stories.js and stats.js each put one function on window.VIEWS. It is called once, with the helpers in
  // `kit`, and gives back what its page can do:
  //   ready()          whether there is anything to show. If not, its entry, addresses and small pieces are left out.
  //   open(view, arg)  the page at #/view/arg, as { title, draw, key }, or null when there is no such page. Addresses
  //                    with one key are one page: going between them keeps the scroll and the focus.
  //   home(), person(id), year(year), names()   its small pieces on other pages, each only where it has one.
  // What a page keeps in its own variables outlives a redraw. A file, or its data, may be missing.
  const NEWER = ['timeline', 'stories', 'stats']
  const kit = Object.freeze({
    el, svg, count, day, ended, fold, has, EVENT, RATING, ACCESS, RESULT,  // building, and words
    data: () => K, person, claim: id => X.claim.get(id), source: id => X.source.get(id),  // the case as it is now
    nameOf, years, yearsText, sideName, generationName, conclusion, named, recordsOf,  // what to call things
    badge, mark, quarter, sideTag, personLink, proofLink, links, quote, empty, freshClass,  // small pieces
    field, picker, seekBox, table, printButton,  // lists and what stands above them
    go, redraw: () => render(true), piece,  // moving about, and what another page has to say
  })
  const views = new Map(Object.entries(window.VIEWS || {}).map(([name, make]) => [name, make(kit)]))
  const ready = name => Boolean(views.get(name)?.ready())

  function piece(name, place, ...about) {
    return ready(name) && views.get(name)[place] ? views.get(name)[place](...about) : null
  }

  // Drawing and moving about

  let wanted = null, shownView = ''

  function route() {
    const [, view = '', arg = ''] = location.hash.split('/')
    let id = ''
    try { id = decodeURIComponent(arg) } catch { id = '' }
    if (K.share && (view === 'research' || view === 'question')) return ['home', 'home', home, 'Home']
    if (view === 'tree' || view === 'radar') return ['tree', 'radar', () => tree('radar', id), 'Family tree']
    if (view === 'pedigree') return ['tree', 'pedigree', () => tree('pedigree', id), 'Family tree']
    if (view === 'person') return ['people', `person/${id}`, () => personView(id), person(id)?.name || 'Not found']
    if (view === 'proof') return ['tree', `proof/${id}`, () => proof(id), 'Proof']
    if (view === 'people') return ['people', 'people', people, 'People']
    if (view === 'sources' || view === 'source') return ['sources', `sources/${id}`, () => sources(id), 'Sources']
    if (view === 'research') return ['research', `research/${id}`, Object.hasOwn(RESULT, id) ? () => searchLog(id) : research, 'Research', id]
    if (view === 'question') return ['research', `question/${id}`, () => question(id), 'Question']
    const name = view === 'story' ? 'stories' : view
    if (ready(name)) {
      const page = views.get(name).open(view, id) || { title: 'Not found', draw: missing }
      return [name, page.key || `${view}/${id}`, page.draw, page.title]
    }
    return ['home', 'home', home, 'Home']
  }

  function footer() {
    const { living, unsure } = K.counts
    let privacy = 'This copy was made for family. People who may be living are not named, as far as the dates in this tree show.'
    if (!K.share) {
      privacy = `Private. This names ${living ? count(living, 'living person', 'living people') : 'no living people'}`
      privacy += unsure ? ` and ${count(unsure, 'person', 'people')} who may be living.` : '.'
    }
    byId('foot').replaceChildren(el('p', {}, privacy), el('p', {}, `Updated ${K.built} · Made with Kinsmith`))
  }

  function render(keep) {
    const main = byId('main')
    const [section, view, draw, title, anchor] = route()
    const active = document.activeElement
    const key = wanted || active?.dataset?.key
    const caret = active?.selectionStart
    const scroll = scrollY
    const open = new Map([...main.querySelectorAll('details[data-open]')].map(d => [d.dataset.open, d.open]))
    const same = view === shownView
    main.replaceChildren(...[draw()].flat(Infinity).filter(Boolean))
    main.className = `frame view-${view.split('/')[0]}`
    if (same || keep) {
      for (const d of main.querySelectorAll('details[data-open]')) if (open.has(d.dataset.open)) d.open = open.get(d.dataset.open)
    }
    const menu = [...document.querySelectorAll('[data-nav]')]
    for (const link of menu) link.hidden = NEWER.includes(link.dataset.nav) && !ready(link.dataset.nav)
    const entries = menu.filter(link => !link.hidden).length
    // On a phone five entries fit in one row. More of them stand in two rows of the same length.
    document.querySelector('.top nav').style.setProperty('--columns', entries > 5 ? Math.ceil(entries / 2) : entries)
    for (const link of menu) {
      if (link.dataset.nav === section) link.setAttribute('aria-current', 'page')
      else link.removeAttribute('aria-current')
    }
    document.title = `${title} · ${K.title}`
    footer()
    const again = key && main.querySelector(`[data-key="${CSS.escape(key)}"]`)
    if (again) {
      again.focus({ preventScroll: true })
      if (caret !== undefined && caret !== null && again.setSelectionRange && again.type !== 'search') again.setSelectionRange(caret, caret)
    } else if (active?.tagName === 'H1' || (!same && shownView && !keep)) main.querySelector('h1')?.focus({ preventScroll: true })
    if (keep || same) scrollTo(0, scroll)
    else if (shownView) scrollTo(0, 0)
    if (anchor && !same && !keep) {
      const spot = byId(anchor)
      spot?.scrollIntoView()
      spot?.querySelector('h2')?.setAttribute('tabindex', '-1')
      spot?.querySelector('h2')?.focus({ preventScroll: true })
    }
    shownView = view
    wanted = null
  }

  // `focus` is the data-key of what takes the focus there. With `instead`, Back does not return to where this was called:
  // for steps through many addresses of one page, such as the years.
  function go(hash, { focus, instead } = {}) {
    if (focus) wanted = focus
    if (location.hash === hash) return render(true)
    history[instead ? 'replaceState' : 'pushState'](null, '', hash)
    render(false)
  }

  // Keeping up with the research

  function changes(before, after) {
    const seen = rows => new Map(rows.map(r => [r.id, JSON.stringify(r)]))
    const changed = new Set()
    for (const group of ['people', 'claims', 'questions', 'stories']) {
      const old = seen(before[group] || [])
      for (const row of after[group] || []) if (old.get(row.id) !== JSON.stringify(row)) changed.add(row.id)
    }
    for (const claim of after.claims) if (changed.has(claim.id)) changed.add(claim.person)
    const needs = seen(before.needs)
    for (const need of after.needs) if (!needs.has(need.id)) changed.add(`need-${need.id}`)
    return changed
  }

  function announce(before) {
    const news = byId('news')
    const added = K.people.length - before.people.length
    const sure = list => list.filter(c => c.rating === 'confirmed').length
    const proved = sure(K.claims) - sure(before.claims)
    const parts = []
    if (added > 0) parts.push(`${count(added, 'new person', 'new people')}`)
    if (proved > 0) parts.push(`${count(proved, 'link')} confirmed`)
    news.textContent = 'Updated' + (parts.length ? `: ${parts.join(', ')}` : '')
    news.classList.add('show')
    clearTimeout(announce.timer)
    announce.timer = setTimeout(() => {
      news.classList.remove('show')
      fresh = new Set()
      for (const n of document.querySelectorAll('.fresh')) n.classList.remove('fresh')
    }, 6000)
  }

  function watch() {
    if (K.share) return
    setInterval(() => {
      if (document.hidden || byId('finder').open) return
      const script = el('script', { src: `data.js?${Date.now()}` })
      script.onload = () => {
        script.remove()
        const next = window.KIN
        if (!next || next.revision === K.revision) return
        const before = K
        fresh = changes(before, next)
        load(next)
        render(true)
        announce(before)
      }
      script.onerror = () => script.remove()
      document.head.append(script)
    }, 4000)
  }

  load(window.KIN)
  if (K.share) document.querySelector('[data-nav="research"]').remove()
  finder()
  byId('skip').addEventListener('click', () => byId('main').focus())
  addEventListener('hashchange', () => render(false))  // Back too. A second drawing would take the focus off the heading.
  addEventListener('beforeprint', () => { for (const d of document.querySelectorAll('main details')) d.open = true })
  render(false)
  watch()
})()
