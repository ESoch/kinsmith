// Kinsmith, AGPL-3.0-only with an additional permission: see LICENSE and ADDITIONAL-PERMISSION.md at https://github.com/ESoch/kinsmith
'use strict'
// The stats: how far the tree goes, how sure it is and where it comes from. How this file hangs in the page is said in
// app.js. Every number here leads to what it counts, a list at #/stats/WHAT or elsewhere in the page, and so does every
// cell of the figure.
;(window.VIEWS = window.VIEWS || {}).stats = kit => {
  const { el, count, data, person, claim, source, day, generationName, sideName, conclusion, named, nameOf } = kit
  const { quarter, mark, badge, empty, table, RATING, RESULT } = kit

  // How a place in the pedigree can be filled, the surest first. Each has its sign, and a place that nobody is in has none.
  const PLACES = ['confirmed', 'probable', 'family', 'uncertain']
  // What the second agent did, and what each one counts.
  const REVIEWS = [['passed', 'Passed', 'review'], ['returned', 'Sent back', 'review'], ['taken_back', 'Taken back', 'link']]
  const FOLD = 8
  const DAYS = 12  // the most days of growth that are shown without folding the earliest away

  const stats = () => data().stats
  const number = n => el('b', {}, n.toLocaleString('en'))
  const address = (...what) => `#/stats/${what.map(encodeURIComponent).join('.')}`
  const section = (title, ...content) => el('section', {}, el('h2', {}, title), content)
  const plural = generation => generation === 1 ? 'Parents' : `${generationName(generation)}s`
  const sideWords = side => `${sideName(side)} side`

  // The four numbers

  // A year with the words before it in small letters, such as "about 1594".
  function dated(words) {
    const [, before, year] = words.match(/^(\D*)(\d.*)$/) || [null, '', words]
    return [before ? el('small', {}, before) : null, year]
  }

  // A year that nothing settled carries has the open sign beside it, and the list behind it says why.
  function headline() {
    const { people, counts, earliest } = data()
    const figure = (key, href, big, one, many, open) => el(href ? 'a' : 'div', {
      href, 'data-key': `st-${key}`, 'aria-label': open ? `${one}, ${big}, not settled` : null,
    }, el('b', {}, typeof big === 'number' ? big.toLocaleString('en') : dated(big), open ? mark('uncertain') : null), ' ',
      el('span', {}, big === 1 || !many ? one : many))
    return el('div', { class: 'stats-head' },
      figure('people', '#/people', people.length, 'person', 'people'),
      figure('links', address('links'), stats().links.length, 'link established', 'links established'),
      figure('records', address('records'), counts.records, 'separate record', 'separate records'),
      earliest ? figure('earliest', address('earliest'), earliest.year, 'earliest year', null, !earliest.proved)
        : figure('earliest', null, 'None yet', 'earliest year'))
  }

  // How far each side goes

  const filled = row => PLACES.flatMap(state => row[state].map(() => state))

  const LIMIT = /^(after|before|by|since|from|until)\b/i

  // The years the people of a generation were born in, where the tree has them.
  function born(generation) {
    const written = data().lines.filter(line => line.generation === generation)
      .map(line => person(line.person)?.years.find(y => y.event === 'birth')?.date).filter(Boolean)
    // Each year with the limit its own words put on it, if any: "after 1850" is never told as "about 1850".
    const ends = written.flatMap(words => (words.match(/\d{4}/g) || []).map(year => {
      const limit = LIMIT.exec(words)?.[1].toLowerCase()
      return { year: +year, limit, way: !limit ? 0 : /^(before|by|until)$/.test(limit) ? -1 : 1 }
    }))
    if (!ends.length) return null
    ends.sort((a, b) => a.year - b.year || a.way - b.way)
    const first = ends[0], last = ends[ends.length - 1]
    const rough = written.some(words => !/^\d{4}$/.test(words) && !LIMIT.test(words))
    const said = end => end.limit ? `${end.limit} ${end.year}` : `${end.year}`
    const from = `${rough && !first.limit ? 'about ' : ''}${said(first)}`
    return `born ${first.year === last.year && first.way === last.way ? from : `${from} to ${said(last)}`}`
  }

  // The ancestors found in one generation on one side, a sign for each. Where nearly all are found, it helps to see that
  // some are still missing; further back the places double and only what was found says anything.
  function cell(side, row, across) {
    const held = filled(row), many = held.length
    const near = row.places <= 16 && many < row.places && (many >= row.places * 0.75 || (row.places === 2 && many === 1))
    const split = PLACES.filter(state => row[state].length).map(state => `${row[state].length} ${RATING[state].word.toLowerCase()}`)
    const where = `${plural(row.generation)}${side ? `, ${sideWords(side)}` : ''}`
    return el('td', { 'data-place': `${side}-${row.generation}`, colspan: across }, many ? el('a', {
      class: 'stats-cell', href: address('place', side, row.generation), 'data-key': `st-c-${side}-${row.generation}`,
      'aria-label': `${count(many, 'ancestor')}${near ? ` of ${row.places}` : ''}, ${where}: ${split.join(', ')}`,
    }, held.map(state => mark(state)), near ? el('small', { class: 'stats-of' }, `${many} of ${row.places}`) : null)
      // A side with nobody beyond the parents says so once.
      : row.generation === 2 ? el('small', { class: 'stats-yet' }, 'Not found yet') : null)
  }

  // One figure for the whole tree: a row for each generation, the oldest on top as the tree is drawn, and a column for
  // each side.
  function reach() {
    const sides = stats().reach.filter(side => side.branch)
    const parents = stats().reach.find(side => !side.branch).generations[0]
    const rows = [parents, ...sides.flatMap(side => side.generations)]
    const title = 'How far each side goes'
    if (!rows.some(row => filled(row).length)) {
      return section(title, empty('Each ancestor your agent finds will be marked here, by side and generation.'))
    }
    const deepest = Math.max(2, ...rows.filter(row => filled(row).length).map(row => row.generation))
    const nobody = generation => ({ generation, places: 2 ** (generation - 2), confirmed: [], probable: [], family: [], uncertain: [] })
    const head = generation => {
      const years = born(generation)
      return el('th', { scope: 'row' }, el('b', {}, plural(generation)), ' ', years ? el('small', {}, years) : null)
    }
    const used = state => state !== 'family' || rows.some(row => row.family.length)
    const table = el('table', { class: 'stats-tree' },
      el('thead', {}, el('tr', {}, el('td', {}), sides.map(({ branch }) =>
        el('th', { scope: 'col' }, quarter(branch), el('span', { class: 'stats-side-name' }, sideWords(branch)))))),
      el('tbody', {},
        Array.from({ length: deepest - 1 }, (_, i) => deepest - i).map(generation => el('tr', {}, head(generation),
          sides.map(side => cell(side.branch, side.generations.find(row => row.generation === generation) || nobody(generation))))),
        el('tr', {}, head(1), cell(0, parents, 4))))
    // On a phone a side with more to show gets more of the width.
    const room = sides.map(side => Math.min(12, Math.max(3, ...side.generations.map(row => filled(row).length))))
    table.style.setProperty('--sides', room.map(share => `minmax(0, ${share}fr)`).join(' '))
    return section(title,
      el('p', { class: 'note' }, 'One mark for each ancestor found. A mark is only as sure as the weakest link on the way ' +
        'to that person.'),
      el('p', { class: 'stats-key' }, PLACES.filter(used).sort((a, b) => (a === 'uncertain') - (b === 'uncertain'))
        .map(state => el('span', {}, mark(state), RATING[state].word))),
      // On a phone the columns have room for the sign of a side only, so the names stand here.
      el('p', { class: 'stats-sides-key', 'aria-hidden': 'true' },
        sides.map(({ branch }) => el('span', {}, quarter(branch), sideWords(branch)))),
      table)
  }

  // Where the evidence comes from

  function groups(by, title, found, more) {
    const row = ({ name, sources }) => el('li', {}, el('a', { href: address(by, name), 'data-key': `st-${by}-${name}` },
      el('span', { class: 'stats-name' }, el('span', { class: 'title' }, name), ' ', number(sources.length)),
      el('span', { class: 'stats-marks', 'aria-hidden': 'true' }, sources.map(() => el('i')))))
    const list = rows => el('ul', { class: 'rows' }, rows.map(row))
    // A list just over the fold is shown whole: two rows are no reason to hide them.
    const shown = found.length > FOLD + 2 ? FOLD : found.length
    return el('div', {}, el('h3', {}, title), list(found.slice(0, shown)),
      shown < found.length ? el('details', { 'data-open': `stats-${by}` },
        el('summary', { 'data-key': `st-more-${by}` }, `${found.length - shown} more ${more}`), list(found.slice(shown))) : null)
  }

  function evidence() {
    const { kinds, sites } = stats()
    return section('Where the evidence comes from', kinds.length ? [
      el('p', { class: 'note' }, 'One mark for each separate record.'),
      el('div', { class: 'stats-two' },
        groups('kind', 'By kind of record', kinds, 'kinds'),
        groups('site', 'By website', sites, 'websites')),
    ] : empty('Each record your agent reads will be marked here, by its kind and by its website.'))
  }

  // How it grew, what was looked for and what the second agent did: the private page only.

  // Rows of [address, key, words, number, what is counted], each with a bar as long as its share of the largest.
  function tallies(rows, more = '', most = Math.max(...rows.map(row => row[3]))) {
    return el('ul', { class: `rows stats-tallies${more}` }, rows.map(([href, key, words, n, unit]) => {
      const bar = n ? el('i') : null
      if (bar) bar.style.width = `${(100 * n) / most}%`
      const inside = [el('span', { class: 'stats-name' }, words), ' ',
        el('span', { class: 'stats-track', 'aria-hidden': 'true' }, bar),
        el('span', { class: 'stats-n' }, number(n), unit ? ` ${unit}` : '')]
      return el('li', {}, n ? el('a', { href, 'data-key': key }, inside) : el('div', {}, inside))
    }))
  }

  const some = rows => rows.some(row => row[3])

  // The links established: said in a line while there are one or two days of them, and from the third day on drawn as
  // the total climbing.
  function grew() {
    const days = stats().growth
    const title = 'How it grew'
    const links = n => n === 1 ? 'link' : 'links'
    if (!days.length) return section(title, empty('The days on which links were established will be shown here.'))
    if (days.length < 3) {
      return section(title, el('p', { class: 'stats-grew' }, days.map((each, i) => [i ? ' and ' : null,
        el('a', { href: address('day', each.day), 'data-key': `st-day-${each.day}` }, number(each.links.length),
          i ? ` on ${day(each.day)}` : ` ${links(each.links.length)} established on ${day(each.day)}`)])))
    }
    let total = 0
    const rows = days.map(each => {
      total += each.links.length
      return [address('by', each.day), `st-day-${each.day}`, day(each.day), total, links(total)]
    })
    const list = shown => tallies(shown, ' stats-growth', total)
    const early = rows.length > DAYS ? rows.slice(0, 2 - DAYS) : []
    return section(title, el('p', { class: 'note' }, 'Links established so far, after each day on which a second agent passed any.'),
      early.length ? el('details', { 'data-open': 'stats-days' },
        el('summary', { 'data-key': 'st-more-days' }, count(early.length, 'earlier day')), list(early)) : null,
      list(rows.slice(early.length)))
  }

  function lookedFor() {
    const found = stats().searches
    const rows = Object.entries(RESULT).map(([result, words]) => [`#/research/${result}`, `st-search-${result}`, words, found[result]])
    return section('What was looked for', some(rows) ? tallies(rows)
      : empty('Every search will be counted here, also one that found nothing.'))
  }

  function secondAgent() {
    const done = stats().reviews
    const rows = REVIEWS.map(([name, words, unit]) => {
      const n = done[name].length
      return [address('review', name), `st-review-${name}`, words, n, n === 1 ? unit : `${unit}s`]
    })
    return section('What the second agent did', some(rows) ? [tallies(rows),
      el('p', { class: 'note' }, 'A question looked at twice counts as two reviews. Links taken back were approved once ' +
        'and no longer stand.')]
      : empty('What a second agent passes, sends back and takes back will be counted here.'))
  }

  function page() {
    return [
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, 'Stats')),
      el('p', { class: 'stats-lead' }, 'How far back this family goes, how sure that is, and where the evidence comes from.'),
      headline(),
      el('p', { class: 'note' }, 'A link is established when a second agent agrees that it is confirmed or probable. ' +
        'Copies of one record count as one.'),
      reach(),
      evidence(),
      // The copy for relatives has nothing about the research.
      stats().growth ? [grew(), el('div', { class: 'stats-two' }, lookedFor(), secondAgent())] : null,
    ]
  }

  // The list behind a number. Each row is { key, href, title, meta }.

  const claimRow = id => {
    const found = claim(id)
    return found
      ? { key: id, href: `#/proof/${id}`, title: conclusion(found), meta: [badge(found.rating), found.review && day(found.review.date)] }
      : { key: id, title: 'A link that has been taken out of the tree' }
  }

  // One record: the source it is called after, or a copy where only a copy was read.
  function recordRow(id) {
    const copies = data().sources.filter(s => s.record === id && s.id !== id)
    const first = source(id) || copies[0]
    const also = source(id) && copies.length ? `Also read in ${count(copies.length, 'copy', 'copies')}` : null
    return { key: id, href: `#/source/${first.id}`, title: named(first), meta: [first.kind, also] }
  }

  const records = () => data().sources.filter(s => !s.picture)  // the picture of a place says nothing about the family
  const recordRows = () => [...new Set(records().map(s => s.record))].map(recordRow)

  // The ancestors of one generation on one side, the surest first. Each place is told by the nearest person below it:
  // "Silas Quill’s father’s mother".
  function placeRows(row) {
    const at = new Map()
    for (const line of data().lines) {
      if (!at.has(line.number)) at.set(line.number, [])
      at.get(line.number).push(line)
    }
    const rated = line => line.weakest === 'vouched' ? 'family' : line.weakest
    return PLACES.flatMap(state => row[state].map(n => {
      let from = n
      const roles = []
      do {
        roles.unshift(from % 2 ? 'mother' : 'father')
        from = Math.floor(from / 2)
      } while (from > 1 && !at.has(from))
      const below = at.has(from) ? at.get(from)[0].person : data().root
      const path = `${nameOf(below)}’s ${roles.join('’s ')}`
      return { key: n, people: (at.get(n) || []).filter(line => rated(line) === state).map(line => line.person), meta: [badge(state), path] }
    }))
  }

  const asked = id => data().questions.some(q => q.id === id) ? `#/question/${id}` : null

  // One row for each review, so a question that was looked at twice stands there twice.
  function reviewRows(name) {
    if (name === 'taken_back') return stats().reviews[name].map(claimRow)
    const titles = new Map([...data().activity.map(a => [a.question, a.title]), ...data().questions.map(q => [q.id, q.title])])
    return stats().reviews[name].map((id, i) =>
      ({ key: `${id}-${i}`, href: asked(id), title: titles.get(id) || 'A question that is no longer asked' }))
  }

  // Everything that carries the earliest year: a date of a person or of a claim, by the rule of _earliest in site.py. A
  // claim with no page of its own in the copy for relatives leads to the person.
  function earliestRows(year) {
    const has = words => new RegExp(`(?<!\\d)${year}(?!\\d)`).test(words || '')
    const kin = new Map(data().people.filter(p => p.id === data().root || p.branch !== null).map(p => [p.id, p]))
    const beside = [...kin.values()].flatMap(p => p.years.map(y => ({ p, y })))
    const people = beside.filter(({ y }) => !y.claim && has(y.date)).map(({ p, y }) => ({
      key: `${p.id}-${y.event}`, href: `#/person/${p.id}`, title: p.name,
      meta: [`${y.event === 'birth' ? 'Born' : 'Died'} ${y.date}`],
    }))
    const chosen = new Set(beside.map(({ y }) => y.claim))
    const claims = data().claims.filter(c => c.rating !== 'rejected' && kin.has(c.person) && has(c.date_short)
      && (chosen.has(c.id) || !['birth', 'death'].includes(c.event)))
      .map(c => c.bare ? { ...claimRow(c.id), href: `#/person/${c.person}`, title: `${nameOf(c.person)}: ${conclusion(c)}` } : claimRow(c.id))
    return [...people, ...claims]
  }

  // { title, rows } for #/stats/WHAT, or null where no number leads there.
  function behind(what) {
    const [by, ...rest] = what.split('.')
    const name = rest.join('.')  // the name of a website has dots of its own
    const list = (title, rows, why) => ({ title, rows, why })
    if (by === 'links') return list('Links established', () => stats().links.map(claimRow))
    if (by === 'records') return list('Separate records', recordRows)
    if (by === 'earliest') {
      const words = data().earliest?.year, year = words?.match(/\d{4}/)?.[0]
      return year ? list(`The earliest year: ${words}`, () => earliestRows(year),
        data().earliest.proved ? null : 'Not settled yet: the date, or the link to that person, is still open.') : null
    }
    if (by === 'kind' || by === 'site') {
      const group = stats()[`${by}s`].find(g => g.name === name)
      return group ? list(group.name, () => group.sources.map(recordRow)) : null
    }
    if (by === 'place') {
      const [side, generation] = rest
      const row = stats().reach.find(r => String(r.branch) === side)?.generations.find(g => String(g.generation) === generation)
      if (!row || !filled(row).length) return null
      return list(`${plural(row.generation)}${+side ? `, ${sideWords(+side)}` : ''}`, () => placeRows(row))
    }
    // The links of one day, or all there were once it had passed.
    if (by === 'day' || by === 'by') {
      const days = (stats().growth || []).filter(each => by === 'day' ? each.day === name : each.day <= name)
      return days.some(each => each.day === name)
        ? list(`Established ${by === 'day' ? 'on' : 'by'} ${day(name)}`, () => days.flatMap(each => each.links).map(claimRow)) : null
    }
    if (by === 'review') {
      const words = REVIEWS.find(r => r[0] === name)?.[1]
      return words && stats().reviews ? list(`${words} by the second agent`, () => reviewRows(name)) : null
    }
    return null
  }

  function listRow({ key, href, title, meta, people }) {
    const facts = (meta || []).filter(Boolean)  // each in its own span, so that two of them never run together
    const under = facts.length ? el('span', { class: 'meta' }, facts.map(fact => el('span', {}, fact))) : null
    if (people) {
      // Two who are both put forward for one place are one row, each with a way to their page.
      return el('li', { class: 'stats-people' },
        el('p', { class: 'title' }, people.map((id, i) => [i ? ' or ' : null,
          person(id) ? el('a', { href: `#/person/${id}`, 'data-key': `st-row-${key}-${id}` }, nameOf(id)) : nameOf(id)])),
        under)
    }
    const inside = [el('span', { class: 'title' }, title), under]
    return el('li', {}, href ? el('a', { href, 'data-key': `st-row-${key}` }, inside) : el('div', {}, inside))
  }

  function listView({ title, rows, why }) {
    const view = table('stats', rows, listRow, 'Nothing is counted here yet.')
    view.redraw()
    return [
      el('p', { class: 'crumbs' }, el('a', { href: '#/stats', 'data-key': 'st-back' }, 'Stats'), ' / What is counted'),
      el('header', { class: 'head' }, el('h1', { tabindex: -1 }, title)),
      why ? el('p', { class: 'note' }, mark('uncertain'), why) : null,
      view.total, view.holder,
    ]
  }

  return {
    ready: () => Boolean(stats()),
    open: (view, what) => {
      if (!what) return { title: 'Stats', draw: page }
      const found = behind(what)
      return found ? { title: found.title, draw: () => listView(found) } : null
    },
    // On Home, at the foot of "How sure it is".
    home: () => el('p', { class: 'note' }, el('a', { href: '#/stats', 'data-key': 'to-stats' }, 'How far each side goes')),
  }
}
