# The record and site data

`kinsmith/data/records.json` says which kinds of record can name a parent, and where and when they exist.
`kinsmith/data/sites.json` says which websites an agent may use. Both were last checked on 2026-12-29; two site rows again on 2026-12-30.
A row may carry `gap`, the seconds to leave between requests where the owner asks for more than three.

## Countries with a list

A place in one of these gets the records of that country. The list is made from `records.json`, and a test holds it
to it.

England and Wales, Scotland, Ireland, United States, Canada, Australia, Poland, Germany, Italy, Norway, Sweden, Netherlands, France, Mexico, Ukraine, Belarus, Lithuania, Russia.

## Countries not on the list

`kinsmith/data/countries.json` names the countries there are, and those that a family writes for 1700 to 1950, with no
records for any. It is there so that none of them is taken for a town whose country was left out.

The `Elsewhere` rows answer for a place that is known but whose country is not listed. They name kinds of record that
exist in most of the world. Each says to find out when the record began in that country before searching.

Each has an earliest year, so that nobody is sent after passenger lists for someone born in 1724. A year with a
`source` is the year a listed country's page gives. **A year without one is a rule of ours and not a law**: death
registration (1825), censuses naming children or adults (1830), tax, poll and militia lists (1300), newspaper death
notices (1830), gravestones (1500), passenger lists and naturalization (1820) and family papers (1500). Naturalization
is offered up to age 60 in every country, also a rule of ours. Tax lists are listed for `Elsewhere` only, because no
country's lists were checked.

## Ukraine, Belarus, Lithuania and Russia

These four share the kinds other countries have, plus two of their own: the revision list (the tax censuses of the
Russian Empire) and the confession list. Church and religious registers are under `baptism`, `church-marriage` and
`burial`; the 1897 census is under the census kinds.

- They describe lands under Russian rule. Western Ukraine under Austria had other records.
- Belarus and Lithuania church registers start at 1600 on the strength of one article's abstract about registers of the
  17th to 20th centuries.
- Jewish, Lutheran, Catholic and Orthodox registers began at different dates. A cell gives the earliest, and where a
  source says more, the note does too.
- Confession lists are given for Ukraine and Russia only, and the 1918 civil registry for Ukraine and Russia only.
- Several archive portals in these countries did not answer a page reader or refused `robots.txt`, so they are marked
  `account`. Few of their pages could be read.
- Russia has no open archive site in the list. Its three `open` rows are two societies for Germans from Russia and a
  library of texts, which is of little use to most families.

## How they were made

Each `from` year has a `source` page that was opened and read. Official archives and libraries came first. Where they
refused automated reading, another published page was used, never another way into the same site. Several dates rest
on weaker sources: Wikipedia in various languages, genealogy guides (Poland's church registers, Italy, Mexico,
Canada, the 1939 Register),
one local history society (English gravestones) and one library finding aid (early Virginia registers).

For sites, the home page, `robots.txt` and, where a link was found, the terms were read.

| `access` | Meaning |
|---|---|
| `open` | It read normally and no rule against agents or automation was found. That is not a promise none exists. |
| `account` | It needs a sign-in or payment, limits automated use, or refused or challenged the reader. |
| `no-agents` | Its terms or `robots.txt` name AI agents or bots. |

## What `save` does with every site, listed or not

- A group in `robots.txt` for an agent that runs Kinsmith or answers for a person (ClaudeBot, Claude-User,
  Claude-SearchBot, Claude-Web, anthropic-ai, GPTBot, ChatGPT-User, OAI-SearchBot, PerplexityBot, Perplexity-User) counts
  as well as the group for everyone, and a group that names kinsmith decides alone. Names that only collect training text
  (CCBot, Google-Extended, Applebot-Extended, Bytespider) do not count.
- `Crawl-delay` is waited out up to 60 seconds. A site that asks for longer is not fetched from.
- A copy of a page (the Wayback Machine, archive.today, arquivo.pt and other web archives, r.jina.ai) is read only where
  the page could be: not from a site that is closed to agents, that refused in this case, or whose `robots.txt` bars it.
  A short archive link that does not say which page it is of is refused.

A site marked `account` because it refused a reader may be perfectly open in a person's own browser. Where nothing was
read, `holds` says so.

## Warnings and optional fields

`from` and `to` are the first and the last year that a kind of record covers in that country: the English census ends
in 1921, the last one open to readers. A kind is offered only for those years. `to` is `null` where there is no last
year.

A country's cell may carry two more fields. `tip` is added to the row's tip, so the person using Kinsmith sees it.
`names: "father"` marks a register with no box for a mother: the row is then not offered for a question about a mother.

## Facts checked again

Read on 2026-12-29.

| Fact | Page |
|---|---|
| Marriages in England and Wales before 4 May 2021 name fathers only; some births before 1875 were never registered | <https://www.gov.uk/government/publications/discover-your-family-history/discover-your-family-history-accessible-version> |
| Irish civil marriages name the couple's fathers; no mothers are listed | <https://www.familysearch.org/en/blog/ireland-marriage-records> |
| Massachusetts: towns ordered to record from 1639, statewide from 1841 | <https://www.familysearch.org/en/wiki/Massachusetts_Vital_Records> |
| Massachusetts death records from 1841 can give parents' names | <https://www.familysearch.org/en/search/collection/1463156> |
| Enslaved people are not named in the 1850 and 1860 slave schedules, with rare exceptions | <https://narations.blogs.archives.gov/2010/03/19/family-tree-friday-slave-schedules/> |
| Ages over 15 in the 1841 census were to be rounded down to five years | <https://en.wikipedia.org/wiki/United_Kingdom_census,_1841> |
| The 1939 Register: taken 29 September 1939, exact dates of birth, no birthplaces | <https://en.wikipedia.org/wiki/National_Registration_Act_1939> |
| Dutch civil records from 1811 (parts of the south from 1795); deaths name the parents | <https://www.familysearch.org/en/wiki/Netherlands_Civil_Registration> |
| The earliest surviving Irish parish register starts in 1619 | <https://www.irishgenealogynews.com/2019/02/irelands-earliest-surviving-register-is.html> |

The pages of the National Archives (England) and of Findmypast refused automated reading, so nothing here rests on
them that was not already cited.

## Sources for the field methods

| Method | Page |
|---|---|
| A later child may be given a dead child's name | <https://en.wikipedia.org/wiki/Necronym>, <https://vitabrevis.americanancestors.org/2016/01/names-the-same> |
| Patronymics | <https://en.wikipedia.org/wiki/Patronymic_surname>, <https://en.wikipedia.org/wiki/Dutch_name>, <https://en.wikipedia.org/wiki/Welsh_surnames> |
| The year began on 25 March before 1752 | <https://en.wikisource.org/wiki/Calendar_(New_Style)_Act_1750> |

## Search addresses of the sign-in sites

`./kinsmith lookup` writes addresses for the owner to open. Each format comes from public code or notes, read on
2026-12-29. **None was tried: no search page was opened, signed in or out.** A site may change its format at any time.

| Site | Where the format is documented |
|---|---|
| FamilySearch: `q.` fields, years as `from` and `to` | <https://github.com/rootsdev/gensearch/blob/master/src/sites/familysearch.js>, <https://github.com/RobPavey/wikitree-sourcer/blob/main/extension/site/fs/core/fs_uri_builder.mjs> |
| Ancestry: `name=Given_Surname`, `birth=YEAR_Place` | <https://github.com/RobPavey/wikitree-sourcer/blob/main/extension/site/ancestry/core/ancestry_uri_builder.mjs> |
| Ancestry: `birth_x=N-0-0` for N years either side | <https://github.com/GaryJones/genealogy-skills/blob/main/skills/ancestry-research/references/search-syntax.md>, <https://github.com/devoncarew/prosapia/blob/main/.claude/skills/genealogy-research/sites.md> |
| Findmypast: names, years with an offset, place, relatives | <https://github.com/RobPavey/wikitree-sourcer/blob/main/extension/site/fmp/core/fmp_uri_builder.mjs> |
| MyHeritage: names, events, relatives, `%2F3` for a space | <https://github.com/rootsdev/gensearch/blob/master/src/sites/myheritage.js>, <https://github.com/RobPavey/wikitree-sourcer/blob/main/extension/site/mh/core/mh_uri_builder.mjs> |
| MyHeritage: `me.true+mer.N` for N years either side | <https://github.com/JustCarmen/webtrees-fancy-research-links/blob/main/plugins/INT_MyHeritagePlugin.php>, <https://github.com/WolfgangBux/avunculus/blob/main/frontend/src/personLookup.js> |

Less sure than the rest:

- A Findmypast offset is rounded up to 2, 5, 10, 20 or 40. Only 0 and 2 were seen in the examples.
- MyHeritage was seen with `mer.2` and `mer.10` only, so a wider range is searched as 10. Its year range and its
  place were seen in separate examples, not in one value.

The statements in the agent's page on these sites (`signed-in-sites.md`):

| Statement | Page |
|---|---|
| FamilySearch terms, updated 2023-09-01: viewing and saving for personal use; no bulk download or scraping without written permission; no mention of AI agents | <https://www.familysearch.org/en/legal/terms> |
| Findmypast refused an automated read of its terms | <https://www.findmypast.co.uk/terms-and-conditions> |
| Ancestry and Fold3 are free in US National Archives research rooms | <https://www.archives.gov/digitization/digitized-by-partners> |
| Some FamilySearch records open only at a center or affiliate library | <https://en.wikipedia.org/wiki/FamilySearch> |
| FamilySearch's catalog can be searched by place, and many of its records are not indexed | <https://familytreemagazine.com/websites/familysearch/familysearch-search-records/> |
| Full-text search reads deeds, wills, court and other records by machine, can be limited to one image group, and its transcripts have mistakes. That witnesses and heirs can be found follows from its reading every word | <https://cms-z-assets.familysearch.org/ae/13/2adc1336c3433fd0a78607269526/a-new-way-to-search-adamspeless.pdf> |
| Some Ancestry collections are an index only | <https://redir.ancestry.help/hc/en-us/articles/53933269983507-Source-and-Collection-Information> |
| The library edition of Ancestry offers "Download Image" for a record with a picture, and "Printer Friendly" for an index alone | <https://proquest.libguides.com/ancestrylibraryedition/email> |
| FamilySearch image messages. The help article refused an automated read, so this rests on a public project that quotes it | <https://articles.familysearch.org/hc/en-us/articles/41693898891931>, <https://github.com/Kinprove/genealogy-research-recipes/blob/main/skills/genealogy-research-recipes/recipes/familysearch-practical-record-workflows.md> |

## Family tree files and other addresses

| What the program relies on | From |
|---|---|
| In GEDCOM 7, sex is not to be inferred from `HUSB` or `WIFE`, and the `PRIVACY` notice is not recommended | <https://gedcom.io/specifications/FamilySearchGEDCOMv7.html> |
| Gramps can export a living person as "[Living]", keeps their family links, and drops the events of a family with a living partner | <https://github.com/gramps-project/gramps/blob/master/gramps/gen/proxy/living.py> |
| The other country addresses of Ancestry and Findmypast. No search was tried on them | <https://github.com/RobPavey/wikitree-sourcer/blob/master/extension/manifest.json> |

## How to correct a row

1. Open the page that shows the right fact. It must be one you have read, with an `https` address.
2. Change the value and its `source` together. For a site, update `access`, `tip`, `source` and `checked`.
3. Run `python3 scripts/test.py tests.test_data`.

Leave a cell out rather than fill it from memory. A wrong early year sends people after records that never existed; a
wrong late year stops the program looking for records that do.

## What is uneven

- **One place stands for a country.** United States civil births and marriages start at 1639 and deaths at 1841 on
  Massachusetts, Canada's civil dates use Nova Scotia (1864) and Australia's use Tasmania (1838). Most states began
  much later, so an American search before 1900 may be for a record that was never made. The row's tip says so.
- **A start year is the earliest, not the usual.** Church registers in particular often survive only from much later.
- **Parent strength is one value per kind**, so it cannot differ by country.
- **A country with more rows is not better recorded.** It means more was checked.

## What is missing

Missing means not verified, unless a reason is given.

- Civil death: England and Wales are left out because the certificate has no box for parents. Only Scotland, France, the
  Netherlands, Australia and the United States are listed.
- Church records: no United States church marriages.
- Census: none for Australia (the early musters mostly do not list households), Germany, Poland or Mexico.
- Social Security and national insurance: United States only. No public United Kingdom series was found.
- Newspapers: England and Wales, Ireland, United States and Australia only. Gravestones: England and Wales and the
  United States only.
- Wills, land, school, military, passenger, naturalization, guardianship, notarial and family papers cover only some
  countries. Canada has no probate, land, school or notarial cell.
- Some statements in `holds`, `lacks` and `tip` are general advice with no single source.

## Place names

An alias is matched at the end of the place text, and the longest wins, so `New South Wales` beats `Wales`.

- English and Scottish counties that also name places elsewhere are left out (Kent, Essex, Norfolk, Sutherland).
- Two-letter codes that are words or foreign province codes are left out (`CA`, `IN`, `OR`, `ME`, `PA`, `LA`, `WA`).
- `Russian Empire` alone reads as Russia. With `Poland`, `Lithuania`, `Belarus`, `Ukraine` or a listed governorate
  before it, it reads as that country.
- `Lemberg` is left out: under Austria it had none of the Russian records.
- `Georgia` means the American state, unless it is written `Republic of Georgia` or `Soviet Georgia`, and the owner is
  told that it was read so. `America` alone and `Galicia` are not listed, because each could be two places.
- Historic names map to one modern country. Much of `Prussia`, including `Posen` when written before it, is now Poland:
  `Posen, Prussia` reads as Germany, `Posen` alone as Poland. Baden and Alsace have changed hands too.
- `United Kingdom` and `UK` alone read as England and Wales.

Sites also use `anywhere`, and `Spain` for the one Spanish archive.
