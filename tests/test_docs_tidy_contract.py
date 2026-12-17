# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The tidy contract in the docs matches the code (issue #384).

tidy preserves a dirty phase checkout in a scoped commit before it switches, and
PHILOSOPHY.md hard line 4 forbids state that traps the next run. The docs said
tidy refuses a dirty tree; they must say what the code does.
"""

from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs" / "paths-and-ownership.md"


def test_the_docs_say_tidy_preserves_a_dirty_tree() -> None:
    text = DOCS.read_text(encoding="utf-8")
    assert "refuses a dirty tree" not in text
    assert text.count("preserves a dirty tree in a scoped commit") == 2
