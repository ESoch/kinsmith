# Sites that need a sign-in

**Notice: keeping to each site's terms and conditions is the owner's own responsibility.** This is not legal advice, and terms change.

**Never sign in, and never drive FamilySearch, Ancestry, Findmypast or MyHeritage with a script, a web tool or a browser tool,** even when the owner's browser is signed in. The owner opens the page and saves it. One exception: a site the owner has turned on with `./kinsmith allow` (see below).

Always out: signing in for anyone, bulk downloading, and getting round a block or a challenge.

What each said when checked on 2026-12-29:

- **FamilySearch**: [its terms](https://www.familysearch.org/en/legal/terms) allow viewing and saving for personal use, and forbid bulk download and scraping without written permission. They do not mention AI agents.
- **Ancestry**: its terms forbid automated access beyond ordinary human use, and using its data to train AI.
- **MyHeritage**: its terms prohibit AI agents and bots. It can never be turned on.
- **Findmypast**: it refused automated reading, of its terms too, so those were not read.

## Where to look

- With none yet, FamilySearch first: it is free with an account. Findmypast has British and Irish records. Ancestry and MyHeritage are subscriptions.
- Free elsewhere: [US National Archives research rooms](https://www.archives.gov/digitization/digitized-by-partners) give Ancestry and Fold3. Some FamilySearch records open only [at a FamilySearch Center or affiliate library](https://en.wikipedia.org/wiki/FamilySearch). Have the owner ask their library before anyone pays.
- FamilySearch has a name search of indexed records, and a [catalog by place](https://familytreemagazine.com/websites/familysearch/familysearch-search-records/) with films that were never indexed: those are read page by page.
- Its [full-text search](https://cms-z-assets.familysearch.org/ae/13/2adc1336c3433fd0a78607269526/a-new-way-to-search-adamspeless.pdf) covers machine-read deeds, wills, court books and more. It reads every word, so look for witnesses and heirs too. With a common surname, limit it to one film. The transcript has mistakes: read the page itself.
- On Ancestry, check that a collection holds images before anyone pays for it: [some are an index only](https://redir.ancestry.help/hc/en-us/articles/53933269983507-Source-and-Collection-Information).

## Ask for one page

It should take the owner two minutes. Get the address, then send one message.

    ./kinsmith lookup P2 --for birth --site familysearch

- **The link**, as printed.
- **The right entry**: the name, the years, the place, and the relatives it should name.
- **A wrong one**: a namesake with other parents or another spouse, another town, a date that cannot fit, or a page from a family tree.
- **What to save**: the image as `documents/NAME.jpg`, and the page that describes it (collection, film, image number) as `documents/NAME.pdf`.

Run the `need add` command at the end of the output, so the search stays on the owner's list.

## Is there an image at all?

- FamilySearch ([help](https://articles.familysearch.org/hc/en-us/articles/41693898891931), read second hand): "Images Available" names where to see it. "Unable to Display Image" means FamilySearch may not share it: ask whoever keeps the record. "Image Unavailable" is usually for a while.
- Ancestry ([library edition](https://proquest.libguides.com/ancestrylibraryedition/email)): a record with a picture offers "Download Image". One that is only an index offers "Printer Friendly".
- Findmypast and MyHeritage: not checked. Ask the owner to copy what stands beside the entry.

Refused the same way signed out and signed in usually means a contract forbids it, and an account will not help. A refusal that changes after signing in is worth another try.

## When it is locked

- A film locked on one site is sometimes open on another under the same film number. Image numbers can differ, so match the page by what is on it.
## When the owner has allowed it

Your brief names the sites, and a name covers the site's other country addresses. A site it does not name is not allowed: give the owner links only.

- Use only a browser tool the owner already has, in a tab you opened. The owner signs in, never you, and you never ask for a password.
- One page at a time, only pages a person would open for this question. No scripts, no batch of addresses, no downloading of whole films or result lists.
- Stop at the first challenge, warning or refusal, and put it on the owner's list.
- Do not search for living people there either.
- Write in the source how the page was opened, such as "read in the owner's browser".

## Leads, never evidence

A family tree another member made, or a hint the site suggests, only says where to look. Follow its sources to the record, and cite the record.
