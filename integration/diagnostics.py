"""Compile invalid controllers against the workspace library using the installed generator."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check(driver, workspace, root):
    library = workspace / "packages" / "scoop.openapi"
    source = (workspace / "fixtures" / "invalid.scoop").read_text(encoding="utf-8")
    manifest = f"""schema = 1
[cone]
group = "example"
name = "invalid"
version = "0.1.0"
kind = "library"

[dependencies]
"scoop:scoop.openapi" = {{ path = {json.dumps(str(library))}, version = "0.2.0" }}
"""
    (root / "Cone.toml").write_text(manifest, encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "invalid.scoop").write_text(source, encoding="utf-8")
    result = subprocess.run(
        [driver, "check", "--release", "--offline"],
        cwd=root,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    errors = [
        line.removeprefix("// expect: ")
        for line in source.splitlines()
        if line.startswith("// expect: ")
    ]
    if result.returncode == 0 or not errors:
        raise AssertionError("Expected compilation errors")
    missing = [
        error
        for error in errors
        if "error[GENERATOR_DIAGNOSTIC]: " + error not in result.stdout
    ]
    if missing:
        print(result.stdout)
        raise AssertionError(f"Missing diagnostics: {missing}")
    print(f"Verified {len(errors)} generator diagnostics")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        check(sys.argv[1], Path(__file__).resolve().parents[1], Path(temp))
