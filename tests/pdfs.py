"""Small PDFs made by hand, and a stand-in for `pdftotext` where a test is about what is done with its answer."""

import contextlib
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

STAND_IN = """#!{python}
import re, sys, time
with open({log!r}, "a") as log:
    log.write("run\\n")
data = open(sys.argv[-2], "rb").read()
if not data.startswith(b"%PDF-"):
    sys.exit(1)
if b"(SLOW)" in data:
    time.sleep(60)
for stream in re.findall(rb"stream\\n(.*?)endstream", data, re.S):
    sys.stdout.buffer.write(b"".join(line + b"\\n" for line in re.findall(rb"\\((.*?)\\) Tj", stream)) + b"\\f")
sys.exit(0 if b"%%EOF" in data else 1)  # one cut short gives what it can, and says it failed
"""


def small_pdf(*pages, padding=0):
    """A PDF with these words as the text of its pages. A page of "" has none, as a scan does."""
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for words in pages:
        lines = b" 0 -14 Td ".join(b"(%s) Tj" % line.encode("ascii") + b"\n" for line in words.split("\n") if line)
        draw = b"BT /F1 12 Tf 20 750 Td\n" + lines + b"ET\n" if lines else b""
        kids.append(b"%d 0 R" % (len(objects) + 1))
        page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>"
        objects.append(page % (len(objects) + 2))
        objects.append(b"<</Length %d>>stream\n%sendstream" % (len(draw), draw))
    objects[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(kids), b" ".join(kids))
    out, places = b"%PDF-1.4\n" + (b"%" + b"x" * padding + b"\n" if padding else b""), []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start, size = len(out), len(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size + b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (size, start)


@contextlib.contextmanager
def stand_in():
    """`pdftotext`, stood in for by a script that gives back what `small_pdf` wrote. Yields how often it has run."""
    with tempfile.TemporaryDirectory() as temp:
        log, tool = Path(temp) / "log", Path(temp) / "pdftotext"
        tool.write_text(STAND_IN.format(python=sys.executable, log=str(log)), encoding="utf-8")
        tool.chmod(0o700)
        with mock.patch.dict(os.environ, {"PATH": temp + os.pathsep + os.environ.get("PATH", "")}):
            yield lambda: len(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else 0
