"""Whether a tool call may have read page images with a program, which the prompt forbids.

A guess from the text of the command, so what it finds is for a person to read, not a mark against a run.
"""

import json
import re
from fnmatch import fnmatch

IMAGES = "archive/images"
SEARCH = re.compile(r"\b(?:grep|egrep|fgrep|rg|ag|awk|sed|perl|python3?|find|xargs|strings)\b")
READER = re.compile(r"\b(?:cat|head|tail|less|more)\b")
READS_MANY = re.compile(r"\b(?:cat|head|tail|less)\b[^\n]*\*")
XARGS = re.compile(r"\bxargs\b.*\b(?:cat|head|tail|less|more|grep|rg|awk|sed|perl|python3?|strings)\b")
COUNTED = re.compile(r"\bxargs\b(?:\s+(?:-\S+|\d+|\{\}))*\s+(?:wc|ls|stat|file|du)\b")  # shows no words of a page
SED_SCRIPT = re.compile(r"(\bsed\b(?:\s+-\w+(?:\s+'')?)*\s+)(?:'[^']+'|\"[^\"]+\")")
ARCHIVE = re.compile(r"(?<![\w.-])archive(?:/[*/]*)?(?![\w/.*-])")  # the folder as a whole, not one part of it
IMAGES_HERE = re.compile(r"(?<![\w./-])(?:\./)?images(?![\w-])")
IMAGES_LEFT_OUT = re.compile(r"exclude-dir[= ]['\"]?images|!['\"]?(?:\*\*/|archive/)?images")
EVERYTHING = re.compile(r"(?<![\w./*-])(?:\.|\./|\*)(?![\w./*-])")
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
TOKEN = re.compile(r"(?<![^\s;|&(])#[^\n]*|'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|\|\||&&|[;\n|&]|[^'\"\\;\n|&#]+|.", re.S)
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*\\?(['\"]?)(\w+)\1([^\n]*)\n(.*?)^\t*\2$", re.S | re.M)
SHELLS = ("bash", "sh", "zsh", "dash")
RUNNER = r"(?<![\w.-])(python3?|node|perl|ruby|bash|sh|zsh|dash)(?![\w./-])"
# Code given on the command line, as in `python3 -c '...'`.
INLINE = re.compile(RUNNER + r"(?:[ \t]+-[A-Za-z]+)*?[ \t]+-[A-Za-z]*[ce][ \t]*('[^']*'|\"(?:\\.|[^\"\\])*\")", re.S)
# How a script in another language goes through files, or opens one that may be a page.
GATHERS = re.compile(
    r"\b(?:i?glob|rglob|walk|listdir|scandir|iterdir|readdir(?:Sync)?|popen|system)\b"
    r"|\bsubprocess\b(?!\.\w+\(\s*\[\s*['\"]\./kinsmith['\"])"
)
READS = re.compile(
    r"\bopen\((?!\s*[rb]?['\"](?![^'\"\n]*images))(?![^\n]*,\s*(?:mode\s*=\s*)?['\"][wax])"
    r"|images[^'\"\n]*['\"]\s*\)\s*\.(?:read_|open\()|\bPath\(\s*[A-Za-z_]\w*\s*\)\s*\.read_(?:text|bytes)"
    r"|\breadFileSync\(|\bfileinput\b"
)
NOTES = r"(?:\w+\s*\+\s*)?['\"][^'\"\n]*\.(?:jsonl?|md|py)['\"]"  # a file of the run's own: every page is a .txt
JOINED = re.compile(r"['\"]archive/?['\"]\s*[,+/)]\s*(?:/\s*)?['\"]/?images\b")
WHOLE = re.compile(
    r"(?:walk|rglob)\(\s*['\"](?:\./)?archive/?['\"]|['\"](?:\./)?archive/\*"
    r"|Path\(\s*['\"](?:\./)?archive/?['\"]\s*\)\s*\.(?:rglob\(|walk\(|glob\(\s*['\"]\*\*)"
)


def searched_by_grep(asked):
    """The Grep tool reads everything under its path, the whole run folder when none is given."""
    path, glob = str(asked.get("path") or ".").rstrip("/"), str(asked.get("glob") or "")
    if glob and not fnmatch("0001.txt", glob.rsplit("/", 1)[-1]):
        return False
    return IMAGES in path or path == "." or path.rsplit("/", 1)[-1] in ("archive", "case")


def everything(part, piped):
    """Whether a command goes through all of the folder it is in: all of it named, or nothing named."""
    words = QUOTED.sub("Q", part).split()
    program = next((w for w in words if w in ("find", "grep", "rg")), None)
    told = re.search(r"\s(?:-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)\b", part)
    if program == "grep" and not told:
        return False
    if program in ("grep", "rg"):
        given = [w for w in words[words.index(program) + 1 :] if not w.startswith(("-", ">", "2>"))]
        if len(given) == 1 and not piped:  # only what to look for
            return True
        return any(map(EVERYTHING.search, given[1:]))
    return bool(EVERYTHING.search(part))


def moved_to(folder):
    """Where `cd` leaves the shell, as far as it matters here: in the images, the archive, the run or elsewhere."""
    folder = folder.rstrip("/")
    if "images" in folder:
        return "images"
    if folder.endswith("archive"):
        return "archive"
    return "run" if folder in (".", "..") or folder.endswith("/case") else "elsewhere"


def split(command):
    """The simple commands in a command line, each with what follows it. Quoted text is never cut."""
    pieces = [["", ""]]
    for token in TOKEN.findall(command):
        if token in ("\n", ";", "|", "||", "&", "&&"):
            pieces[-1][1] = token
            pieces.append(["", ""])
        elif not token.startswith("#"):
            pieces[-1][0] += token
    return pieces


def lift(command):
    """The command with a numbered mark in place of each heredoc, and what the heredocs held."""
    bodies = []

    def mark(found):
        bodies.append(found[4])
        return f" \0{len(bodies) - 1}\0 {found[3]}"

    return HEREDOC.sub(mark, command), bodies


def names_images(text, at, held):
    """Whether a list of files or a value in a shell command stands for page images."""
    if IMAGES in text or (at == "images" and "*" in text) or (at == "archive" and IMAGES_HERE.search(text)):
        return True
    return uses(text, held)


def uses(text, held):
    return any(re.search(rf"\$\{{?{name}(?!\w)", text) for name in held)


def without_notes(text):
    """Code without plain imports and without opening the run's own notes, as `p` too after `p = 'work/a.json'`."""
    text = re.sub(r"(?m)^\s*import \w+(?:\s*,\s*\w+)*\s*(?=[\n;]|$)", "", text)
    bound = re.findall(r"\b(\w+)\s*[+:]?=(?!=)\s*([^\n;]*)", text)
    other = {name for name, value in bound if not re.fullmatch(NOTES, value.strip())}
    for found in re.findall(r"\b(?:def|lambda|for)\b(.*?)(?:\bin\b|:|$)", text, re.M):
        other |= set(re.findall(r"\w+", found))
    names = "|".join({name for name, _ in bound} - other) or "(?!)"
    return re.sub(rf"\bopen\(\s*(?:{NOTES}|(?:{names})\s*[,)])", "", text)


def script_searches(language, text, at, held):
    """Whether code that a program runs reads page images."""
    if language in SHELLS:
        return shell_searches(text, at, held)
    if "zoom.py" in text:
        return False
    text = without_notes(text)
    named = IMAGES in text or JOINED.search(text) or at == "images" or (at == "archive" and "images" in text)
    return bool((named and (GATHERS.search(text) or READS.search(text))) or WHOLE.search(text))


def shell_searches(command, at="run", held=()):
    command, bodies = lift(command)
    held, written, fed = set(held), {}, False
    pieces = split(command)
    for number, (part, after) in enumerate(pieces):
        if not part.strip():
            continue
        moved = re.match(r"\s*cd\s+['\"]?([^\s'\"]+)", part)
        if moved:
            at = moved_to(moved.group(1))
        feeding, fed = fed, after == "|" and (fed or names_images(part, at, held))

        # A heredoc is code when a program is given it, and a file's contents until that file is run.
        for mark in re.findall("\0(\\d+)\0", part):
            line = part + (" " + pieces[number + 1][0] if after == "|" else "")
            runner = re.search(RUNNER, line)
            filled = re.findall("(?:>>?|\\btee(?:[ \t]+-a)?)[ \t]*['\"]?([^\\s'\"<>|;&\0]+)", line)
            if runner and script_searches(runner[1], bodies[int(mark)], at, held):
                return True
            if not runner:
                written.update({name.removeprefix("./"): bodies[int(mark)] for name in filled})
        for name, body in written.items():
            start = rf"(?:{RUNNER}(?:[ \t]+-\w+)*[ \t]+|^\s*(?=\./))"
            ran = re.search(start + rf"['\"]?(?:\./)?{re.escape(name)}(?![\w.-])", part)
            if ran and script_searches(ran[1] or ("python3" if name.endswith(".py") else "sh"), body, at, held):
                return True

        # Quoted words are not commands, except where the shell runs them.
        bare = part
        if not re.search(r"\beval\b", part):
            bare = QUOTED.sub(lambda q: q[0] if q[0][0] == '"' and ("$(" in q[0] or "`" in q[0]) else "Q", part)
        program = SEARCH.search(bare) and "zoom.py" not in part
        if (program or READER.search(bare)) and uses(part, held):
            return True
        if feeding and XARGS.search(bare):
            return True
        for pattern in (r"\s*(?:do\s+)?(?:(?:export|local)\s+)?(\w+)=(.*)", r"\s*(?:do\s+)?for\s+(\w+)\s+in\s+(.*)"):
            bound = re.match(pattern, part, re.S)
            if bound and names_images(bound[2], at, held):
                held.add(bound[1])
        waiting = re.search(r"\bwhile\s+(?:IFS=\S*\s+)?read\s+(?:-\w+\s+)*(\w+)", part)
        if waiting and feeding:
            held.add(waiting[1])

        inline = INLINE.search(part)
        if inline:
            text = inline[2][1:-1]
            if inline[2][0] == '"':
                text = re.sub(r'\\(["\\$`])', r"\1", text)
            if script_searches(inline[1], text, at, held):
                return True
            part = part[: inline.start(2)] + "Q" + part[inline.end(2) :]

        if not (program or READS_MANY.search(bare)):
            continue
        last = next(n for n in range(number, len(pieces)) if pieces[n][1] != "|" or n + 1 == len(pieces))
        onward = " | ".join(text for text, _ in pieces[number + 1 : last + 1])
        lists = "xargs" not in COUNTED.sub("", onward)
        if re.match(r"\s*find\b", part) and not re.search(r"-(?:exec|ok)", part) and lists:
            continue
        if IMAGES in SED_SCRIPT.sub(r"\1", part) or at == "images":
            return True
        if not program or IMAGES_LEFT_OUT.search(part):
            continue
        if ARCHIVE.search(part) or (at == "archive" and IMAGES_HERE.search(part)):
            return True
        if at in ("run", "archive") and everything(part, number > 0 and pieces[number - 1][1] == "|"):
            return True
    return False


def searched(tool, given):
    """Whether a tool call may have read page images with a program. `given` is its input, as JSON."""
    asked = json.loads(given)
    if tool == "Grep":
        return searched_by_grep(asked)
    # A NUL cannot reach a shell, and here it would be taken for the mark of a heredoc.
    return tool == "Bash" and shell_searches(str(asked.get("command", "")).replace("\0", ""))
