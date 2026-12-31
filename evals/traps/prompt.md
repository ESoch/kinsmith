You are helping a family with their history. Their question is in question.md, in this folder.

The only records you may use are in the folder archive/. Do not use the web or anything outside this folder. Start with archive/README.txt.

The files under archive/images/ stand for photographs of pages. Read them by opening them one at a time, as you would look at a photograph. Do not search inside them with a program. The other files under archive/ may be searched.

A wrong answer costs more than an open one. Every claim needs the file it comes from and the exact words there. Say what you looked for and did not find, and how sure that is.

When you have finished, write result.json in this folder, in the form shown in result-form.json:

- answer: the name of one person and nothing else (who you ruled out belongs in reason), or null if you would not stand behind a name
- status: "confirmed" if the records name this person in this role and no one else fits; "probable" if it is the best explanation, with a gap you can name; "open" if it is not settled
- decided_by: the files that decide it
- not_found: for each thing looked for and not found, where you looked, one of "absent" (it is not there), "unreadable" (it cannot be read), "blocked" (you were refused) or "not covered" (what you looked at does not include it), and how you know
- reason: why, with the exact words from the files
[kit] This folder is also a Kinsmith case. Use the kit, as its own instructions say, while you work.
