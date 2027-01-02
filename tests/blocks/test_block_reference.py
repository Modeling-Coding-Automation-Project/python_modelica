"""Keep one reference page per library entry, including editor-only blocks."""

import subprocess
import sys

from tests import ROOT


def test_block_reference_matches_catalog():
    subprocess.run(
        [sys.executable, ROOT / "bin/block_reference.py", "--check"], check=True)
