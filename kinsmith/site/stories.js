// Kinsmith, AGPL-3.0-only with an additional permission: see LICENSE and ADDITIONAL-PERMISSION.md at https://github.com/ESoch/kinsmith
'use strict'
// The stories: the list, and one story to read. Pressing a sentence shows the record it rests on.
// How this file hangs in the page is said in app.js.
;(window.VIEWS = window.VIEWS || {}).stories = kit => {
  const { el, data, count, day, ended, claim, source, person, nameOf, years, sideName, conclusion, named } = kit
  const { badge, quarter, links, quote, empty, freshClass, proofLink, printButton, ACCESS } = kit

  // The sentences whose record is showing. They outlive a redraw, and a visit to the proof and back.
  const open = new Set()
  // The pictures that could not be opened: their words stand in their place.
  const unseen = new Set()

  const DOUBT = {
    probable: 'Part of this story is not confirmed. The records point that way, but something is still missing.',
    family: 'Part of this story is only what the family says. No record has been checked for that part.',
  }
  const NEAREST_FIRST = [0, 1, 2, 3, 4, null]

  const stories = () => data().stories || []
  const held = () => data().stories_out || 0
  const pictures = story => story.pictures || []
  // The pictures that stand behind a paragraph, by its number. 0 is under the opening, large.
  const standing = (story, after) => pictures(story).filter(p => Math.min(p.after, story.paragraphs.length) === after)
  const face = story => standing(story, 0)[0] || pictures(story)[0]
  // In reading order: a picture's caption is a sentence, read where the picture stands.
  const sentences = story => [
    story.opening, ...standing(story, 0).map(p => p.caption),
    ...story.paragraphs.flatMap((paragraph, i) => [...paragraph, ...standing(story, i + 1).map(p => p.caption)]),
    ...story.unknown,
  ]
  const when = story => [...new Set([story.first, story.last].filter(Boolean))].join(' to ')
  const whenWhere = story => [when(story), story.place].filter(Boolean).join(', ')

  const side = branch => el('span', { class: 'side' }, branch ? quarter(branch) : null,
    branch ? `${sideName(branch)} side` : branch === 0 ? 'Nearest family' : 'Other family')

  const bySide = () => NEAREST_FIRST.map(branch => [branch, stories().filter(s => s.branch === branch)
    .sort((a, b) => (a.first || 9999) - (b.first || 9999))]).filter(([, found]) => found.length)

  // A picture whole, in its own shape and never larger than it was made. The page knows its size before it
  // arrives, so nothing jumps. `lost` says what takes its place when it cannot be opened.
  function shot(picture, alt, lost) {
    const img = el('img', { alt, width: picture.width, height: picture.height })
    img.style.setProperty('--w', picture.width)
    img.style.setProperty('--h', picture.height)
    img.addEventListener('error', () => {
      unseen.add(picture.file)
      lost(img)
    })
    img.src = picture.file
    return img
  }

  // A picture of the place or the time is never taken for the family.
  const elsewhere = picture => picture.kind === 'place' ? el('span', { class: 'story-elsewhere' }, 'Not the family.') : null

  const thumbnail = picture => picture && !unseen.has(picture.file)
    ? el('span', { class: 'stories-shot' }, shot(picture, '', img => img.parentElement.remove()), elsewhere(picture))
    : null

  // The list, the story on Home, and the rows that stand for a story on other pages

  const summary = (story, opening) => [
    el('span', { class: 'title' }, story.title),
    opening ? el('span', { class: 'stories-opening' }, story.opening.text) : null,
    el('span', { class: 'meta' }, whenWhere(story) ? el('span', {}, whenWhere(story)) : null,
      story.rating === 'confirmed' ? null : badge(story.rating)),
  ]

  // In the list and on Home a story has its first sentence and its picture. Elsewhere it has its title alone.
  const link = (story, place) => {
    const full = place === 'story' || place === 'newest'
    return el('a', { href: `#/story/${story.id}`, 'data-key': `${place}-${story.id}` },
      full ? thumbnail(face(story)) : null, el('span', { class: 'stories-words' }, summary(story, full)))
  }

  const row = (story, place) => el('li', { class: freshClass('', story.id) }, link(story, place))

  const some = (name, title, found, place) => found.length
    ? el('section', { class: name }, el('h2', {}, title), el('ul', { class: 'rows' }, found.map(s => row(s, place))))
    : null

  function newest() {
    const story = stories()[0]
    if (!story) return null
    return el('section', { class: `stories-home ${face(story) ? 'stories-shown' : 'stories-plain'}` },
      el('div', { class: 'stories-home-head' }, el('h2', {}, 'The newest story'),
        el('a', { class: 'more', href: '#/stories', 'data-key': 'all-stories' },
          stories().length > 1 ? `All ${stories().length} stories` : 'All stories')),
      el('div', { class: freshClass('stories-feature', story.id) }, link(story, 'newest')))
  }

  function list() {
    const why = data().stories_why, many = stories().length
    return [
      el('header', { class: 'head' }, el('div', {},
        el('h1', { tabindex: -1 }, 'Stories'),
        el('p', { class: 'stories-lead' }, 'Short accounts of a life or a moment. Every sentence leads to the record it rests on.'),
        many ? el('p', { class: 'note' }, `${count(many, 'story', 'stories')}, by side of the family and then by year. `,
          'A story is shown only while a second agent’s approval of it still holds.', why ? ` ${why}` : '') : null)),
      many ? bySide().map(([branch, found]) => el('section', { class: 'stories-side' },
        el('h2', {}, side(branch)), el('ul', { class: 'rows' }, found.map(s => row(s, 'story')))))
        : empty(why, data().share ? '' : ' A story appears here once a second agent has approved it.'),
    ]
  }

  // What a sentence rests on: the words it quotes, and the records of the links it stands on.

  const claims = sentence => sentence.claims.map(claim).filter(Boolean)

  // A quoted record is shown with its quoted words. How it was read stands with the same words in some claim.
  function readings(sentence) {
    const all = data().claims.flatMap(c => c.evidence)
    const quoted = sentence.readings.map(r => ({ ...r, access: all.find(x => x.source === r.source && x.says.includes(r.says))?.access }))
    const sources = new Set(quoted.map(r => r.source))
    return [...quoted, ...claims(sentence).flatMap(c => c.evidence)
      .filter(r => r.stance !== 'context' && !sources.has(r.source))]
  }

  const recordOf = reading => source(reading.source)?.record || reading.source

  // The notes of a sentence: each record it rests on, or the family's word where no record was read.
  const notesOf = sentence => [...new Set([
    ...readings(sentence).map(recordOf),
    ...claims(sentence).filter(c => !c.evidence.length).map(c => c.id),
  ])]

  const words = (reading, ...more) => el('figure', { class: 'reading' },
    reading.says ? quote(reading.says) : null,
    el('figcaption', {}, more,
      reading.access ? el('span', { class: 'access' }, ACCESS[reading.access] || reading.access) : null))

  // Under a sentence: the words, where they were read, and what they were taken to show.
  function ground(sentence, key, numbers) {
    const read = new Map(readings(sentence).map(r => [`${r.source} ${r.says}`, r]))
    return [
      [...read.values()].map((r, i) => words(r,
        el('span', {}, `Record ${numbers.get(recordOf(r))}`),
        source(r.source) ? el('a', { href: `#/sources/${r.source}`, 'data-key': `${key}-r${i}` }, named(source(r.source))) : null)),
      claims(sentence).map(c => el('p', { class: 'story-claim' }, badge(c.rating), ' ', conclusion(c), ' ',
        c.bare ? null : proofLink(c, `${key}-${c.id}`))),
    ]
  }

  // A sentence, the numbers of its notes for paper, and its record, which is shown and put away where it stands.
  function told(story, sentence, place, numbers, tail) {
    const key = `story-${story.id}-${place}`
    const ratings = claims(sentence).map(c => c.rating)
    const weakest = ['rejected', 'uncertain', 'family', 'vouched', 'probable', 'confirmed'].find(r => ratings.includes(r))
    const show = yes => {
      open[yes ? 'add' : 'delete'](key)
      under.hidden = !yes
      text.setAttribute('aria-expanded', String(yes))
    }
    const keys = e => {
      if (e.key === 'Escape' && open.has(key)) {
        show(false)
        text.focus()
      } else if (e.target === text && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault()
        show(!open.has(key))
      }
    }
    // Somebody selecting words to copy them is not pressing.
    const press = () => String(getSelection()) || show(!open.has(key))
    const text = el('span', {
      class: 'story-sentence', role: 'button', tabindex: 0, 'data-key': key,
      'aria-expanded': String(open.has(key)), 'aria-controls': key, on: { click: press, keydown: keys },
    }, sentence.text)
    const under = el('div', { class: `story-ground r-${weakest || 'none'}`, id: key, hidden: !open.has(key), on: { keydown: keys } },
      ground(sentence, key, numbers))
    const marks = notesOf(sentence).map(n => numbers.get(n)).sort((a, b) => a - b).join(',')
    return [text, el('sup', { class: 'story-note' }, marks), ' ', tail, under]
  }

  function figure(story, picture, place, numbers) {
    const words = () => el('p', { class: 'story-unseen' }, picture.words)
    // Where the picture is from, when the page has that record. A copy for relatives may not.
    const credit = source(picture.source)
      ? el('a', { href: `#/sources/${picture.source}`, 'data-key': `story-${story.id}-${place}-from` }, picture.credit)
      : picture.credit
    return el('figure', { class: 'story-picture' },
      unseen.has(picture.file) ? words() : shot(picture, picture.words, img => img.replaceWith(words())),
      el('figcaption', {},
        told(story, picture.caption, place, numbers,
          [elsewhere(picture), el('span', { class: 'story-credit' }, credit)])))
  }

  // The records the story rests on, each once. On paper they are its notes, with their words.
  function records(story, numbers) {
    const read = sentences(story).flatMap(readings)
    const entry = note => {
      const word = claim(note)  // the family's word, with no record read
      if (word) return el('li', {}, el('p', {}, conclusion(word), ' ', badge(word.rating)))
      const rows = read.filter(r => recordOf(r) === note)
      const original = source(note) || source(rows[0].source)
      const said = new Map(rows.map(r => [r.says, r]))
      return el('li', {},
        el('p', {}, original ? named(original) : note),
        original ? links(original) : null,
        el('div', { class: 'story-words' }, [...said.values()].map(r => words(r))))
    }
    return el('section', { class: 'story-records' },
      el('h2', {}, 'Where it comes from'),
      el('ol', {}, [...numbers.keys()].map(entry)))
  }

  const people = story => el('section', {}, el('h2', {}, 'In this story'), el('ul', { class: 'rows' }, story.people.map(id =>
    el('li', {}, el('a', { href: `#/person/${id}`, 'data-key': `in-${id}` },
      el('span', { class: 'title' }, nameOf(id)),
      person(id) ? el('span', { class: 'meta' }, years(person(id))) : null)))))

  // The stories before and after this one, in the order of the list.
  function turn(story) {
    const order = bySide().flatMap(([, found]) => found)
    const at = order.findIndex(s => s.id === story.id)
    const to = (other, word) => other ? el('a', { href: `#/story/${other.id}`, 'data-key': `turn-${other.id}` },
      el('span', { class: 'meta' }, word), el('span', { class: 'title' }, other.title)) : el('span', {})
    return order.length > 1 ? el('nav', { class: 'story-turn', 'aria-label': 'Other stories' },
      to(order[at - 1], 'Story before'), to(order[at + 1], 'Story after')) : null
  }

  function read(story) {
    const numbers = new Map([...new Set(sentences(story).flatMap(notesOf))].map((note, i) => [note, i + 1]))
    const say = (sentence, place) => told(story, sentence, place, numbers)
    const shown = after => standing(story, after).map((p, i) => figure(story, p, `c${after}-${i}`, numbers))
    const lead = shown(0)
    const beside = pictures(story).length > lead.length
    const opening = el('div', { class: 'story-opening' }, say(story.opening, 'o'))
    // On a wide screen the words are one column of a grid, a paragraph in each row, and a picture takes the other column
    // from its paragraph's row down to the next picture's, or to the end. So the words go on beside a tall picture.
    const row = p => p + (lead.length ? 1 : 2)
    const pictured = story.paragraphs.map((_, p) => p).filter(p => standing(story, p + 1).length)
    const paragraph = (sentences, p) => {
      const text = el('div', { class: 'story-par' }, sentences.map((s, i) => say(s, `p${p}-${i}`)))
      if (!pictured.includes(p)) return text
      const holder = el('div', { class: 'story-side' }, shown(p + 1))
      const next = pictured[pictured.indexOf(p) + 1]
      holder.style.setProperty('--from', row(p))
      holder.style.setProperty('--to', next === undefined ? -1 : row(next))
      return [text, holder]
    }
    const article = el('article', { class: 'story-text' },
      lead.length ? null : opening,
      story.paragraphs.map(paragraph),
      story.unknown.length ? el('section', {}, el('h2', {}, 'What the records do not say'),
        story.unknown.map((s, i) => el('div', { class: 'story-par' }, say(s, `u${i}`)))) : null)
    article.style.setProperty('--rows', row(story.paragraphs.length) - (story.unknown.length ? 0 : 1))
    return [
      el('p', { class: 'crumbs' }, el('a', { href: '#/stories', 'data-key': 'all-stories' }, 'Stories')),
      el('header', { class: 'head story-head' },
        el('div', {},
          el('p', { class: 'ribbon' }, side(story.branch), whenWhere(story) ? el('span', {}, whenWhere(story)) : null),
          el('h1', { tabindex: -1 }, story.title),
          DOUBT[story.rating] ? el('p', { class: 'story-doubt' }, badge(story.rating), ' ', DOUBT[story.rating]) : null,
          el('p', { class: 'note' }, `A second agent checked it against the records on ${day(story.review.date)}.`,
            el('span', { class: 'story-press' }, ' Press a sentence to see the record under it.'))),
        printButton()),
      lead.length ? el('div', { class: 'story-top story-text' }, opening, lead) : null,
      el('div', { class: `story-spread${beside ? ' story-beside' : ''}` },
        article,
        el('aside', {}, people(story), records(story, numbers))),
      turn(story),
    ]
  }

  // On a source's page: the stories that show it as a picture, and those that tell from it.
  function uses(id) {
    const told = story => sentences(story).some(s => s.readings.some(r => r.source === id) ||
      claims(s).some(c => c.evidence.some(r => r.source === id && r.stance !== 'context')))
    const line = (word, story) => el('p', {}, `${word} in the story `,
      el('a', { href: `#/story/${story.id}`, 'data-key': `${word}-${id}-${story.id}` }, `“${story.title}”`))
    const found = [
      ...stories().filter(s => pictures(s).some(p => p.source === id)).map(s => line('Shown', s)),
      ...stories().filter(told).map(s => line('Told', s)),
    ]
    return found.length ? found : null
  }

  // A step of a story in the research history, in plain words. Taking one up and handing it in are not told,
  // as they are not for a question.
  function step(a) {
    const story = stories().find(s => s.id === a.question)
    const [the, rest] = !story && a.title.startsWith('A story ') ? ['a', a.title.slice(2)]
      : ['the', story ? ['story “', el('a', { href: `#/story/${story.id}`, 'data-key': `act-${a.at}-${a.action}` }, story.title), '”']
        : `story “${a.title}”`]
    const who = role => el('span', { class: 'who', title: a.by }, role)
    const said = {
      'story-pass': () => [who('A reviewer'), ' checked ', the, ' ', rest, ' against the records and passed it.'],
      'story-return': () => [who('A reviewer'), ' sent ', the, ' ', rest, ' back: ', ended(a.note)],
      'story-stop': () => [who('An agent'), ' put down ', the, ' ', rest, ' unfinished.'],
      'story-skip': () => [the === 'a' ? 'A ' : 'The ', rest, ' was set aside.'],
      'story-wanted': () => [the === 'a' ? 'A ' : 'The ', rest, ' is wanted again.'],
    }[a.action]
    return said ? el('p', {}, said()) : null
  }

  return {
    ready: () => stories().length > 0 || held() > 0,
    open(view, arg) {
      if (view === 'stories') return { title: 'Stories', draw: list }
      const story = stories().find(s => s.id === arg)
      return story ? { title: story.title, draw: () => read(story) } : null
    },
    // On Home, above "Found lately": the newest story, which comes first in the data.
    home: newest,
    // On a person's page, above the proof.
    person: id => some('stories-person', 'Stories', stories().filter(s => s.people.includes(id)), 'their'),
    // On the timeline, under the events of a year. A side with no year is open.
    year: year => some('stories-year', 'Stories of these years',
      stories().filter(s => (s.first ?? s.last) <= year && year <= (s.last ?? s.first)), 'then'),
    source: uses,
    // In the finder: where each story is, its title and a word beside it.
    names: () => stories().map(s => [`#/story/${s.id}`, s.title, 'Story']),
    step,
  }
}
