import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

sys.path.insert(0, str(SCRIPTS_DIR))


def run_script(script_name: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """Run one of scripts/*.py as a subprocess (not an import) so CLI-level behavior -
    argparse validation, exit codes, stderr messages - is tested the same way a real
    user or Claude invoking the skill would see it, not just the underlying functions."""
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture
def run():
    return run_script
