"""Check that installing the local CLI leaves the upstream entry point free."""

import tomllib
import unittest
from pathlib import Path


class WindowsDistributionTest(unittest.TestCase):
    def test_independent_names(self):
        root = Path(__file__).resolve().parents[1]
        project = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]
        self.assertEqual(project["name"], "colab-cli-win")
        self.assertEqual(
            project["scripts"], {"colab-cli-win": "colab_cli_win.cli:main"}
        )
        self.assertTrue((root / "src/colab_cli_win/cli.py").is_file())
