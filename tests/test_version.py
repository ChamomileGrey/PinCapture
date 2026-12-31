"""The version stands in four places. Raising it must not forget one of them.

Created: 2026-12-31 by Claude Code
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("file, text", [
    ("pincapture.py", 'APP_VERSION = "{}"\n'),                       # build.py and the workflow look for this line
    ("pincapture.py", "\n#   v{} 20"),                               # the history at the top
    ("CHANGELOG.md", "\n## [{}] - 20"),
    ("README.md", "현재 버전: **{}**"),
])
def test_the_version_is_the_same_everywhere(pc, file, text):
    assert text.format(pc.APP_VERSION) in (ROOT / file).read_text(encoding="utf-8")
