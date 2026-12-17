# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Redaction for git output: URL userinfo (a user name, password or token) is replaced."""

import re

# A remote URL can carry userinfo, and git output reaches summaries and logs.
_URL_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]+@")


def redact_git_text(text: str) -> str:
    """Replace URL userinfo in git output with <redacted>."""
    return _URL_USERINFO.sub(r"\1<redacted>@", text)
