"""Put a copy of the kit and a new case into a sealed folder, so no path in it leads back here."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ".kinsmith-tool"


class Kit:
    """The kit inside one folder. `run` is how a runner enters what the owner said."""

    def __init__(self, folder, person):
        self.folder, self.tool = Path(folder), Path(folder) / TOOL
        shutil.copytree(
            ROOT / "kinsmith", self.tool / "kinsmith", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
        (self.tool / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "kinsmith", self.tool / "scripts" / "kinsmith")
        stage = self.folder / ".new-case"
        self._call("new", str(stage), "--person", person)
        for path in stage.iterdir():
            path.rename(self.folder / path.name)
        stage.rmdir()

    def _call(self, *words):
        command = [sys.executable, "-B", str(self.tool / "scripts" / "kinsmith"), *words]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    def run(self, *words):
        return self._call("--case", str(self.folder), *words)

    def json(self, *words):
        return json.loads(self.run(*words))

    def answer_the_rest(self):
        """Go through the rest of the interview, with an owner who knows nothing more."""
        while (step := self.json("next")["steps"][0])["do"] == "ask":
            self.run("answer", step["topic"], "--unknown")
