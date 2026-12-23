import io
import os
import sys
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

REPOSITORY = "https://github.com/apoorvsingh8/model-fingerprint"


class RepositoryUrlTests(unittest.TestCase):
    def test_pyproject_repository_url(self):
        with (ROOT / "pyproject.toml").open("rb") as file:
            metadata = tomllib.load(file)

        self.assertIn("project", metadata)
        self.assertIn("urls", metadata["project"])
        urls = metadata["project"]["urls"]
        self.assertIn("Repository", urls)
        self.assertEqual(urls["Repository"], REPOSITORY)

    def test_help_includes_repository_without_credentials(self):
        output = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(output):
            from identify.run import main

            try:
                status = main(["--help"])
            except SystemExit as exc:
                status = exc.code

        self.assertIn(status, (None, 0))
        self.assertIn(REPOSITORY, output.getvalue())


if __name__ == "__main__":
    unittest.main()
