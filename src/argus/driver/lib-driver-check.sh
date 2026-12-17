#!/usr/bin/env bash
# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
#
# The readiness report (`--check`).
#
# One line per configured value: the shell variable, its value, and whether a
# flag or the file supplied it. Every schema key has a line, and an optional key
# the file omitted says so rather than reading as a healthy default.
check_config_value() {
  local var="$1" value="" source
  case "$var" in
    PHASE_INCLUDE|PHASE_EXCLUDE) eval "value=\"\${$var[*]-}\"" ;;
    # A heartbeat URL can carry a token in its path, so only its presence is shown.
    HEARTBEAT_URL) [ -z "${!var-}" ] || value="configured (URL not shown)" ;;
    *) value="${!var-}" ;;
  esac
  value="${value//$'\n'/,}"
  eval "source=\"\${ARGUS_SOURCE_$var-}\""
  if [ -z "$source" ]; then
    printf '%s: %s (unset; not in config)\n' "$var" "${value:-<unset>}"
  else
    printf '%s: %s (%s)\n' "$var" "${value:-<empty>}" "$source"
  fi
}

# A missing repair pipeline is reported, not failed: the issue tick runs without
# repair rounds until the file exists, and the config may leave repair off.
check_repair_pipeline() {
  if [ -n "${REPAIR_PIPELINE:-}" ] && [ ! -e "$REPAIR_PIPELINE" ]; then
    echo "MISSING: $REPAIR_PIPELINE (no repair round starts until it exists)"
  fi
}

check() {
  local name label cmd bin selector_rc=0 warned=0 var
  for name in "tmux:$CMD_TMUX" "hermes:$CMD_HERMES" "glide:$CMD_GLIDE"; do
    label="${name%%:*}"; cmd="${name#*:}"
    if bin="$(command -v "$cmd" 2>/dev/null)"; then
      echo "$label: $bin (from '$cmd')"
    elif [ -f "$cmd" ] && [ -x "$cmd" ]; then
      echo "$label: $cmd"
    else
      echo "$label: MISSING (from '$cmd')"
      # hermes sends the notices, so it is needed only when notifications are on.
      if [ "$label" != hermes ] || { [ "${NOTIFY_DISABLED:-0}" != 1 ] && [ -n "${PROFILE:-}" ]; }; then warned=1; fi
    fi
  done
  "$PYTHON" "$ARGUS/gitsync/git_version.py" "$CMD_GIT" || warned=1
  if "$PYTHON" -c 'import yaml' >/dev/null 2>&1; then
    echo "python3: $PYTHON (PyYAML OK)"
  else
    echo "python3: $PYTHON (PyYAML MISSING - runner.py will fail on import)"; warned=1
  fi
  driver_checkout_report
  if command -v flock >/dev/null 2>&1; then
    echo "flock: $(command -v flock)"
  else
    echo "flock: absent (double-start guard falls back to the tmux session check)"
  fi
  if command -v "$CMD_HERMES" >/dev/null 2>&1 \
      && "$CMD_HERMES" -p "$PROFILE" send --list >/dev/null 2>&1; then
    echo "profile '$PROFILE': usable for send"
  elif [ "${NOTIFY_DISABLED:-0}" = 1 ] || [ -z "$PROFILE" ]; then
    echo "profile: notifications off"
  else
    echo "profile '$PROFILE': NOT usable here (need a local Hermes profile with Discord)"
  fi
  # The configuration report: the file it read, then every schema value with the
  # flag-or-file source the module recorded. This is the one place an operator
  # can see which of the two supplied a value, so it is printed before the
  # folder checks that depend on those values.
  echo "config file: ${ARGUS_CONFIG_FILE:-none}"
  echo "configuration precedence: $CONFIG_PRECEDENCE"
  echo "driver home: $ARGUS_DRIVER"
  for var in REPO PIPELINE PHASES_REPO PHASES_DIRECTORY PHASES_BRANCH PHASES_REMOTE PHASE_NUMBER_INPUT PHASE_FILE_INPUT \
             DRIVER PHASE_INCLUDE PHASE_EXCLUDE WF DRIVER_STATE \
             STALE_AFTER_SEC OUTAGE_STALE_SEC QUIET_MINUTES LOG_KEEP_DAYS \
             MERGE_CHECK_MAX RECOVER_OWN_CLAIM PHASE_MACHINE_ID \
             CMD_GLIDE CMD_GIT CMD_TMUX CMD_PYTHON CMD_HERMES CMD_GH \
             SESSION_NAME TMUX_WIDTH TMUX_HEIGHT TMUX_IDLE_WINDOW \
             TMUX_PHASE_WINDOW TMUX_IDLE_SCRIPT TMUX_REFRESH \
             BOARD_REPO BOARD_FILE BOARD_BRANCH BOARD_BACKUP_BRANCH BOARD_REMOTE \
             HERMES_PROFILE_NAME DISCORD_CHANNEL NOTIFY_DISABLED \
             DISCORD_FALLBACK_CHANNEL HEARTBEAT_URL; do
    check_config_value "$var"
  done
  # A folder that does not exist is an error, not a note: the tick it belongs to
  # cannot start, so a report that says nothing about it is a report that reads
  # as healthy.
  for required in "$ARGUS_DRIVER/phase-driver.sh" "$ARGUS/gitsync/main.py" \
                "$PIPELINE"; do
    if [ ! -e "$required" ]; then
      echo "MISSING: $required"
      warned=1
    fi
  done
  check_repair_pipeline
  # The work checkout's git hooks are made ready before the pre_run hook is run
  # here, because that hook refuses a checkout whose hooks are missing or stale.
  # Argus installs them only when commands.hooks-install names the install command.
  # The self-test runs in its own throwaway checkout, so it skips this step.
  if [ "${SELF_TEST_MODE:-0}" = 0 ] && [ -r "$PIPELINE" ]; then
    local hooks_out hooks_rc=0
    hooks_out="$("$PYTHON" "$ARGUS/hooks_setup.py" "$RUN_DIR" --repo "$REPO" "${ARGUS_CONFIG_ARGS[@]}" 2>&1)" || hooks_rc=$?
    [ -z "$hooks_out" ] || printf '%s\n' "$hooks_out"
    [ "$hooks_rc" -eq 0 ] || warned=1
  fi
  # The pipeline's pre_run hook gates every run. Glide runs it from the repository
  # root before a run starts, so run it here once too: a refusing hook fails the
  # check before the first tick. A missing pipeline is already reported above.
  if [ -r "$PIPELINE" ]; then
    local prerun_out prerun_rc=0
    prerun_out="$(cd "$REPO" && "$PYTHON" "$ARGUS/prerun_hook.py" --pipeline "$PIPELINE" 2>&1)" || prerun_rc=$?
    [ -z "$prerun_out" ] || printf '%s\n' "$prerun_out"
    [ "$prerun_rc" -eq 0 ] || return 1
  fi
  # Glide runs each stage with TMPDIR and BUN_TMPDIR set to the stage folder, so a
  # stage does not depend on the default temporary folder. The folder must run a
  # file here, or no stage can start on this machine.
  local stage_rc=0
  "$PYTHON" "$ARGUS/stage_tmpdir.py" "$RUN_DIR/stage-tmp" || stage_rc=$?
  [ "$stage_rc" -eq 0 ] || warned=1
  # The tick schedule is read from the crontab and never edited. A missing line is
  # reported with the exact line to install; it does not fail the readiness report,
  # because a machine without a schedule still has a true report. The self-test
  # does not read the host's crontab.
  if [ "${SELF_TEST_MODE:-0}" = 0 ]; then
    "$PYTHON" "$ARGUS/schedule_check.py" "${ARGUS_CONFIG_FILE:-}" "$RUN_DIR" "${ARGUS_ENTRY:-}" || true
  fi
  echo "work source: ${WORK_SOURCE:-phases}"
  # A halt, and the record a resume reads, in the report an operator runs when
  # the line will not advance. The record is named separately because it survives
  # `clear-halt`, and it is what decides whether the next tick resumes or
  # advances.
  if [ -f "$HALT" ]; then
    echo "halt: $(tr '\n' ' ' <"$HALT")"
  elif [ -f "$HALT_RECORD" ] && halt_record_read "$HALT_RECORD"; then
    echo "halt record: phase $HALT_REC_PHASE (state ${HALT_REC_STATE:-unknown}); the next tick resumes it"
  fi
  # The bundled self-tests run for every work source, before either branch returns.
  "$PYTHON" "$ARGUS/select/next_phase.py" --self-test || warned=1
  "$PYTHON" "$ARGUS/board/reservations.py" self-test || warned=1
  if [ "${WORK_SOURCE:-phases}" = issues ]; then
    for var in BOARD_ISSUES_FILE MACHINE_SETTINGS_FILE ISSUES_REPO ISSUES_PREFERENCE \
        ISSUES_CATEGORY ISSUES_SEARCH ISSUES_TASK_DIR ISSUES_CODEOWNERS_FILE \
        ISSUES_TRUSTED_AUTHORS ISSUES_TRUSTED_APPS ISSUES_TRUSTED_ASSOCIATIONS \
        ISSUES_RESOLVE_TEAMS ISSUES_UNTRUSTED_COMMENTS ISSUES_MAX_COMMENTS \
        ISSUES_MAX_TEXT_BYTES ISSUES_LIST_LIMIT ISSUES_PR_CHECK_MAX ISSUES_CLAIM_ATTEMPTS \
        ISSUES_ANNOUNCE; do
      check_config_value "$var"
    done
    if ! work_preflight; then
      echo "issue preflight: REFUSED ($PREFLIGHT_REASON)"
      return 1
    fi
    local issue_result issue_rc=0
    issue_result="$(coordination_select --read-only)" || issue_rc=$?
    bind_selection_kind "$issue_result"
    report_issue_selection "$issue_result"
    if [ "$issue_rc" -ne 0 ] && [ "$issue_rc" -ne 1 ] && [ "$issue_rc" -ne 3 ]; then
      echo "issue readiness: REFUSED ($(printf '%s' "$issue_result" | selection_value error))"
      return 1
    fi
    local issue_number issue_path
    issue_number="$(printf '%s' "$issue_result" | selection_value issue)"
    issue_path="$(printf '%s' "$issue_result" | selection_value path)"
    if [ -n "$issue_number" ]; then
      echo "next issue: $issue_number ($issue_path)"
      echo "issue run directory: $(run_dir_of "$issue_number" "$issue_path")"
    fi
    echo "issue readiness: accepted (exit $issue_rc)"
    return "$warned"
  fi
  # The launch suffix says whether this machine can actually run what it
  # selects: a folder outside this checkout is readable but not launchable.
  if [ -n "$PHASES_DIRECTORY" ]; then
    if phases_dir_readable; then
      echo "phases dir: $(phases_dir) (configured)"
    else
      echo "phases dir: $(phases_dir) MISSING OR UNREADABLE, this machine's ticks will refuse to launch"
      warned=1
    fi
    phases_dir_is_local \
      || { echo "phases dir: WARNING outside this checkout, so its phases cannot be launched here"; warned=1; }
  fi
  # The first tick refuses for the reasons work_preflight names (an invalid pipeline
  # template, a missing glide, an unreadable phases folder). The report names them
  # here, so a bad setup is seen before the first tick.
  if ! work_preflight; then
    echo "phase preflight: REFUSED ($PREFLIGHT_REASON)"
    warned=1
  fi
  # The configured work-source command line, actually run. A source name nothing
  # recognises and a folder that cannot be read both stop the selector with exit
  # 2 and the reason on stderr, and refusing to launch for either is the
  # behaviour this report exists to confirm. Exit 0 (an item to run) and 1
  # (nothing left to run) are both healthy; only the refusal is not. Exit 1 is healthy
  # only with no output: the nothing-left result prints none, so output with exit 1 is
  # a crash that Python reports as exit 1.
  #
  # Reporting the refusal is not enough on its own, so a refusal is also the
  # exit code. Printing "work source: no-such-soyrce" and exiting 0 reads as a
  # healthy machine with an odd value, which is how a typo in a settings file
  # reaches a line that then refuses to advance every ten minutes.
  mkdir -p "$RUN_DIR"
  "$PYTHON" "$ARGUS/select/next_phase.py" "${ARGUS_CONFIG_ARGS[@]}" --repo "$REPO" \
    "${WORK_SOURCE_FLAGS[@]+"${WORK_SOURCE_FLAGS[@]}"}" >"$RUN_DIR/check-selector.out" 2>"$RUN_DIR/check-selector.err" || selector_rc=$?
  if [ "$selector_rc" -eq 2 ]; then
    echo "work source command line: REFUSED, this machine's ticks will refuse to launch"
    sed 's/^/  /' "$RUN_DIR/check-selector.err" 2>/dev/null || true
    warned=1
  elif [ "$selector_rc" -eq 1 ] && { [ -s "$RUN_DIR/check-selector.out" ] || [ -s "$RUN_DIR/check-selector.err" ]; }; then
    echo "work source command line: UNEXPECTED (status 1 with output; nothing left to run prints none)"
    sed 's/^/  /' "$RUN_DIR/check-selector.err" 2>/dev/null || true
    warned=1
  else
    echo "work source command line: accepted (exit $selector_rc)"
  fi
  if [ -n "${HEARTBEAT_URL:-}" ]; then
    echo "heartbeat: configured (URL not shown)"
  else
    echo "heartbeat: unset"
  fi
  echo "stall threshold: ${STALE_AFTER_SEC}s"
  echo "tmux detached default size: ${TMUX_WIDTH}x${TMUX_HEIGHT} (windows follow the attached client)"
  if tmux_session_exists; then
    echo "tmux session '$SESSION': present (persistent, outlives every phase)"
    tmux_window_exists \
      && echo "  phase window: running, $(tmux_phase_window_geometry)" \
      || echo "  phase window: absent (idle)"
    echo "  title: $("$CMD_TMUX" show-option -t "$SESSION" -v set-titles-string 2>/dev/null || echo '(unset)')"
    echo "  attach read-only: tmux attach -t $SESSION -r"
  else
    echo "tmux session '$SESSION': not created yet (created on the next launch)"
  fi
  return "$warned"
}
