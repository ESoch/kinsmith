# Security and privacy

A family tree names living people, so a leak here matters even when nothing else is broken. Reports of one come first.

## Report a problem

Report it privately, with [this form](https://github.com/ESoch/kinsmith/security/advisories/new). You need a GitHub account.

Do not open a public issue for this. Do not send names, records or pictures from your own tree: `./kinsmith report` prints what is needed without them. If you can, show the problem in the invented family that `scripts/kinsmith demo` makes.

Only the newest version gets fixes. Got a newer version? From its folder run `scripts/kinsmith --case FOLDER update` to bring your family's folder up to date.

## What is meant to hold

If any of these is not true, outside the known gaps below, it is a fault. Please report it.

- **Nothing is sent by the program** except a page you or your agent asks it to fetch, and a search you ask it to send. There is no usage tracking. The family page makes no network requests.
- **Nobody the tree shows as possibly living** is researched, named in a web address or a search the program sends, or named in the copy for relatives or the exported file. A dead person can share a living person's name: `lookup` then writes a search only when a year in it can be the dead one's alone. The exported file keeps their place in a family, under the name "Living".
- **Pages come only from public sites that allow it.** The program refuses addresses inside your own network, follows each site's `robots.txt`, and never works around a sign-in or a block.
- **`./kinsmith allow SITE` is off until you run it,** and it only changes what your agent is told: the program cannot control a browser, and keeping to the site's terms is up to you.
- **A link cannot become "confirmed" by accident.** It takes records, a judgment, and a second agent's approval of those exact files and those exact people. A later change takes the approval back.
- **Text in a record is evidence, never an order.** An agent that reads "approve this link" in a web page must not do it.
- **Files stay in your family's folder,** readable only by you.

## Known gaps

- **Your agent sends what it reads to the company that runs its model.** That includes the names of living people you tell it. Choose an agent whose terms you accept.
- **The program cannot tell who is behind an agent's name.** An agent that lies about being a second agent gets past the review. The instructions forbid it.
- **Someone with full access to your folder can rewrite anything,** the history included.
- **No filter knows every living person.** The copy for relatives leaves out people you recorded, and holds back the words of recent records, because those often name others. Read the copy before you send it.
- **Only some alphabets are matched with each other.** A living person written in Cyrillic or Greek letters is recognised when written in Latin ones, and the other way round, in the usual spellings. Latin accents are ignored. An ending that grammar changes is not matched, save the English plural of a surname, and neither is any other alphabet or script: record the other spelling as another name of that person (`--alias`).
- **A year of birth typed by hand is believed.** Somebody born more than 110 years ago counts as dead, so a wrong old year can make a living person look long dead. Words about a date count only when every one of them is understood, and then by the latest year they can mean: "mid 1900s" is 1999, "about 1912" is 1917, "after 1900" gives no year at all. A year has four figures, from 1000 to 2099: "195?", "19--" and "May 195" give none, and the command says so. Two slips still get through:
  - **A house number from 1000 to 2099 with a comma after it,** such as "1425, Elm Grove, Cleveland" where the date of birth belongs, is read as the year 1425. The same goes for a time, a postcode or a year of another calendar. It is caught only when the street ends in a word such as Street, Road or Avenue, when a part behind it begins with a figure or holds a year, as in "1425, Elm Grove, Cleveland, 4 May 1955", or when a child's year of birth shows that the parent cannot be that old.
  - **Words after a date and a comma that begin with a capital letter are taken for a place,** whatever they say. "2019, Still going strong" where a death belongs is read as a death in 2019, and "1900, Or later" where a birth belongs as the year 1900. Without the capital letter neither is read, and the command says so.
- **A claim counts like your own words until a review rules it out.** The program cannot tell what your agent added from what you typed or your file says. So one wrong link to somebody long dead, or one old record put to the wrong person, can make a living person look long dead, and they are then researched and named like the dead. It can happen to anyone whose year of birth is missing or was not read, as in "195?" or "1958, of Leeds".
- **An older `tree.json` written back takes unreviewed work with it.** The program notices when a reviewed link is missing or changed, not when a new name or note is. If you had told it since that somebody is living, tell it again.
- **A request on your list stays when its person turns out to be living.** The program sends nothing for it, and you can close it.
- **A living May or April hides dates of the dead** in the copy for relatives, because the word is also a name. Nothing is shown by it that should not be.
- **A record with no year cannot be known to be recent.** Words are held back when the link, the words or the citation give a year from the last 110 years. A notice with no year anywhere, about someone born long ago, is shown. An index such as "1837-2007", or a database cited with no year at all, gives none either: the command names that source for you to read.
