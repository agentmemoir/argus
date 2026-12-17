# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
#
# The bash floor. The driver and its helpers need bash 4.4 or newer, and macOS
# /bin/bash is 3.2. phase-driver.sh calls require_bash_4_4 before any other line
# runs. This file must parse under bash 3.2: no associative arrays and no lowercase
# parameter expansion.

# require_bash_4_4 MAJOR MINOR: return 0 when the running bash is 4.4 or newer.
# Otherwise print one named refusal to stderr and return 1.
require_bash_4_4() {
  if [ "$1" -gt 4 ] || { [ "$1" -eq 4 ] && [ "$2" -ge 4 ]; }; then
    return 0
  fi
  printf 'argus: needs bash 4.4 or newer; this bash is %s.%s. Put a newer bash first on PATH (macOS: brew install bash).\n' "$1" "$2" >&2
  return 1
}
