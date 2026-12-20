"""Every script under bin/ starts with a portable shebang: NixOS builders have no /bin/bash, only `env`."""
from __future__ import annotations

import pathlib
import unittest

BIN = pathlib.Path(__file__).resolve().parents[2] / "bin"
PORTABLE = ("#!/usr/bin/env bash", "#!/usr/bin/env python3")


class ShebangTest(unittest.TestCase):
    def test_every_bin_script_uses_env(self) -> None:
        scripts = sorted(path for path in BIN.iterdir() if path.is_file())
        self.assertGreaterEqual(len(scripts), 5, "bin/ holds implausibly few scripts: the guard read the wrong directory")
        wrong = {path.name: path.read_text().splitlines()[0] for path in scripts if path.read_text().splitlines()[0] not in PORTABLE}
        self.assertEqual({}, wrong)


if __name__ == "__main__":
    unittest.main()
