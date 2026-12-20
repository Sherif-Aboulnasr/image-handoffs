import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, PngImagePlugin

HERE = Path(__file__).resolve().parent


class Handoffs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.inbox, self.output, self.archive = (root / x for x in ("inputs", "assets", "originals"))
        for folder in (self.inbox, self.output, self.archive):
            folder.mkdir()
        self.brief = root / "test.md"
        self.source = (HERE / "examples/coast.md").read_text().replace("1440", "8").replace("810", "4")
        self.brief.write_text(self.source)
        self.paths = ["--archive", self.archive, "--output", self.output]
        self.input = self.inbox / "cover.png"
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "fixture")
        Image.new("RGB", (12, 12), "teal").save(self.input, pnginfo=info)
        self.original = self.archive / "coast-v1/cover.png"
        self.copy = self.output / "coast-v1/cover.png"

    def cli(self, command, *args, ok=True):
        p = subprocess.run([sys.executable, "-I", "-B", HERE / "handoff.py", command,
                            self.brief, *args], capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode == 0, ok, p.stderr)
        return p.stdout

    def test_plan_and_invalid_paths(self):
        self.assertEqual(len(self.cli("plan").splitlines()), 2)
        for before, after in [("cover", "../cover"), ("coast-v1", "/outside"),
                              ("trail", "cover"), ("8,", "0,"), ('"width":', '"extra":0,"width":')]:
            self.brief.write_text(self.source.replace(before, after))
            self.cli("plan", ok=False)
        self.assertFalse(self.copy.exists())

    def test_archive_and_replay(self):
        args = [*self.paths, "--inbox", self.inbox, "--slot", "cover"]
        receipt = json.loads(self.cli("import", *args))
        self.assertEqual(self.input.read_bytes(), self.original.read_bytes())
        self.assertEqual(receipt["original_sha256"], sha256(self.input.read_bytes()).hexdigest())
        with Image.open(self.copy) as final:
            self.assertEqual(final.size, (8, 4))
            self.assertNotIn("Comment", final.info)
        self.cli("import", *args, ok=False)
        self.copy.unlink()
        self.cli("import", *args, ok=False)
        self.cli("export", *self.paths, "--slot", "cover")
        self.assertEqual(receipt["export_sha256"], sha256(self.copy.read_bytes()).hexdigest())

    def test_invalid_file(self):
        self.input.write_bytes(b"broken")
        self.cli("import", *self.paths, "--inbox", self.inbox, "--slot", "cover", ok=False)
        self.assertFalse(self.original.exists())

    def test_symlink_refused(self):
        self.copy.parent.symlink_to(self.inbox, target_is_directory=True)
        self.cli("import", *self.paths, "--inbox", self.inbox, ok=False)
        self.assertFalse(self.original.exists())

    def test_adapter_requires_explicit_approval(self):
        adapter = self.inbox / "fixture"
        adapter.write_text('#!/bin/sh\ncat "$(dirname "$0")/cover.png"\n')
        adapter.chmod(0o700)
        args = [*self.paths, "--slot", "cover", "--adapter", adapter]
        self.cli("generate", *args, ok=False)
        self.assertFalse(self.original.exists())
        self.cli("generate", *args, "--allow-spend")
        self.assertEqual(self.input.read_bytes(), self.original.read_bytes())


if __name__ == "__main__":
    unittest.main()
