"""Replay both dated reports in a temporary directory and verify their bytes."""

from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


STUDIES = (
    ("paired-study", "2026-12-23-study"),
    ("replication-study", "2026-12-23-replication"),
)


def main():
    source = Path(__file__).resolve().parent
    originals = source / "results"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        staging = root / "eval"
        results = staging / "results"
        results.mkdir(parents=True)
        for script in source.glob("*.py"):
            shutil.copyfile(script, staging / script.name)

        for action, stem in STUDIES:
            name = f"{stem}-input.json"
            if not (originals / name).is_file():
                raise SystemExit(f"{action}: missing input eval/results/{name}")
            shutil.copyfile(originals / name, results / name)
            run = subprocess.run(
                [sys.executable, "-E", "-s", "-B", "eval/run.py", action],
                cwd=root,
            )
            if run.returncode:
                raise SystemExit(f"{action} failed with exit code {run.returncode}")

            for suffix in (".md", ".json"):
                name = stem + suffix
                original = originals / name
                generated = results / name
                if not original.is_file():
                    raise SystemExit(f"{action}: missing dated original eval/results/{name}")
                if not generated.is_file():
                    raise SystemExit(f"{action}: replay did not produce {name}")
                if generated.read_bytes() != original.read_bytes():
                    raise SystemExit(f"{action}: replay differs from eval/results/{name}")

    print("Both replays matched their dated Markdown and JSON reports byte for byte.")


if __name__ == "__main__":
    main()
