#!/usr/bin/env bash
# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
#
# CI repair rounds for pull requests that wait on review.
#
# Each tick, before new work, gitsync/repair_cli.py reads the checks of every
# awaiting-review pull request and decides. A "repair" decision starts one run of
# `repair.pipeline` in the phase window, so one active run stays the rule. The
# run works in its own temporary git worktree on the pull request's branch: the
# main checkout never moves. The session pushes the agent's commit to that
# branch only (never force) and removes the worktree when it ends. A worktree
# that a crash left behind is removed on the next tick.

# The open pull requests of `issues` work, in the pending-review shape. Only
# branches that an issue run folder records are read (gitsync/repair_cli.py).
# "held" lists the issues whose read failed and that still have attempts left: the
# tick holds new work while it is not empty. "notices" holds one {key, text} Needs
# You notice for each issue whose third attempt failed, until the count clears
# (gitsync/repair_cli.py).
issue_review_snapshot() {
  "$PYTHON" - "$ARGUS" "$REPO" "${ARGUS_CONFIG_ARGS[@]}" <<'PY'
import json
import sys
import time

sys.path.insert(0, sys.argv[1])
import _bootstrap
from argus import conventions
from argus.gitsync.repair_cli import issue_pull_requests

conventions.configure_from_cli(sys.argv[3:])
held, notices = [], []
rows = issue_pull_requests(sys.argv[2], held, notices, now=time.time())
print(json.dumps({"awaiting_review": rows, "held": held, "notices": notices}))
PY
}

repair_worktree() { printf '%s/repair-worktree-%s' "$RUN_DIR" "$1"; }

# The remote this checkout fetches from and pushes to, chosen as default_remote in
# gitsync/git.py chooses it: the checked-out branch's upstream remote, then origin,
# then the only remote. Empty when several remotes give no answer.
repair_remote() {
  local up names count
  if up="$("$CMD_GIT" -C "$1" rev-parse -q --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)"; then
    printf '%s\n' "${up%%/*}"; return 0
  fi
  names="$("$CMD_GIT" -C "$1" remote 2>/dev/null || true)"
  if printf '%s\n' "$names" | grep -qx origin; then printf 'origin\n'; return 0; fi
  count="$(printf '%s\n' "$names" | grep -c . || true)"
  if [ "$count" = 1 ]; then printf '%s\n' "$names"; fi
  return 0
}

# Whether the remote has this commit as one of its branch heads. The remote answers,
# not the local tracking refs, so a clone whose fetch refspec leaves them behind does
# not see a pushed commit as unpushed. No answer counts as not pushed, so the work is kept.
repair_pushed() {
  "$CMD_GIT" -C "$1" ls-remote "$(repair_remote "$1")" 2>/dev/null \
    | S="$2" awk 'index($2, "refs/heads/") == 1 && $1 == ENVIRON["S"] { found = 1 } END { exit !found }'
}

# Remove one repair worktree. Work that never reached the remote is saved first
# (hard line 2): uncommitted edits become one commit on top of HEAD, and a ref
# under refs/argus/repair-backup/ keeps it. Argus never pushes or deletes that
# ref. When the backup fails, the worktree stays and the next tick tries again.
# The second argument is "none" when the round ran no agent: its uncommitted state is
# then the base merge, not repair work, so no edits are saved. Only a commit the
# remote lacks still gets a backup ref.
repair_worktree_remove() {
  local wt="$1" saves="${2:-agent}" key ref tip tree
  key="${wt##*/repair-worktree-}"
  tip="$("$CMD_GIT" -C "$wt" rev-parse -q --verify HEAD 2>/dev/null || true)"
  if [ "$saves" = agent ] && [ -n "$tip" ] && [ -n "$("$CMD_GIT" -C "$wt" status --porcelain 2>/dev/null | head -1)" ]; then
    # Plumbing only: no hook runs, and a missing Git identity cannot refuse it.
    tip="$("$CMD_GIT" -C "$wt" add -A >/dev/null 2>&1 \
      && tree="$("$CMD_GIT" -C "$wt" write-tree)" \
      && "$CMD_GIT" -C "$wt" -c user.name=argus -c user.email=argus@localhost \
        commit-tree "$tree" -p "$tip" -m "argus: repair $key edits that were not committed")" \
      || tip=""
    [ -n "$tip" ] || { notify "Repair $key: Argus could not save the edits in $wt, so it kept the worktree. Copy what you need from it; the next tick tries again."; return 1; }
  fi
  if [ -n "$tip" ] && ! repair_pushed "$wt" "$tip"; then
    ref="refs/argus/repair-backup/$key-$(date +%s)"
    "$CMD_GIT" -C "$REPO" update-ref "$ref" "$tip" \
      || { notify "Repair $key: Argus could not save the work in $wt, so it kept the worktree. Copy what you need from it; the next tick tries again."; return 1; }
    notify "Repair $key: work that was not pushed is saved as $ref (commit ${tip:0:12}). Inspect it with 'git log $ref', and delete the ref when you no longer need it."
  fi
  "$CMD_GIT" -C "$REPO" worktree remove --force "$wt" >/dev/null 2>&1 || rm -rf "$wt"
  "$CMD_GIT" -C "$REPO" worktree prune >/dev/null 2>&1 || true
}

# A tick runs this step only while the phase window is free, so no repair session
# is alive and every repair worktree left here is stale.
repair_worktree_prune() {
  local wt
  for wt in "$RUN_DIR"/repair-worktree-*; do
    [ -e "$wt" ] || continue
    log "removing a stale repair worktree: $wt"
    repair_worktree_remove "$wt" || true
  done
}

# Create the worktree for one round, detached at the fetched pull request branch.
# A detached HEAD lets the round start even when another checkout has the branch.
# The repair pipeline keeps its run folder under the driver's runs folder, so
# when that folder is inside the checkout the worktree gets a link to its top
# directory. The link must be ignored by Git, or the round does not start.
repair_worktree_add() {
  local key="$1" branch="$2" wt top remote
  wt="$(repair_worktree "$key")"
  remote="$(repair_remote "$REPO")"
  "$CMD_GIT" -C "$REPO" fetch --quiet "$remote" \
    "+refs/heads/$branch:refs/remotes/$remote/$branch" >/dev/null 2>&1 \
    || { log "repair $key: could not fetch $branch; the next tick retries"; return 1; }
  "$CMD_GIT" -C "$REPO" worktree add --quiet --detach "$wt" "$remote/$branch" >/dev/null 2>&1 \
    || { log "repair $key: could not add a worktree for $branch; the next tick retries"; return 1; }
  case "$WF" in
    "$REPO"/*)
      top="${WF#"$REPO"/}"; top="${top%%/*}"
      if [ ! -e "$wt/$top" ]; then
        ln -s "$REPO/$top" "$wt/$top"
        # A rule such as `private/` matches the folder but not a link of that
        # name. When the checkout ignores the folder, the link is ignored too,
        # through the shared info/exclude, which Git never commits.
        if ! "$CMD_GIT" -C "$wt" check-ignore -q "$top" \
            && "$CMD_GIT" -C "$REPO" check-ignore -q "$top"; then
          printf '/%s\n' "$top" >>"$("$CMD_GIT" -C "$REPO" rev-parse --path-format=absolute --git-path info/exclude)"
        fi
        if ! "$CMD_GIT" -C "$wt" check-ignore -q "$top"; then
          notify "Repair $key did not start: Git does not ignore '$top' in the checkout, so its link could be committed."
          rm -f "$wt/$top"
          repair_worktree_remove "$wt"
          return 1
        fi
      fi ;;
  esac
}

# A launch that runs no agent is refused, and a refused launch uses no round. The
# reason and the head the launch was made on go to the run folder. The next tick
# takes the counted round back and counts the refusal (repair_cli.py, refused).
# Refusals have their own cap, so a launch that keeps refusing ends in one Needs You.
repair_refuse() {  # <key> <head> <reason>
  local reason
  reason="$(printf '%s' "${3:-no reason recorded}" | head -n 1)"
  log "repair $1: the launch was refused and no agent ran: $reason"
  printf '%s\n%s\n%s\n' "$2" "$(date +%s)" "$reason" >"$RUN_DIR/repair-$1.refused"
}

# The run folder's snapshot before a glide launch. A refused launch is proven only when
# the folder shows that glide's startup failed before any stage (repair_refusal.py).
repair_snapshot() {  # <run folder> <snapshot file>
  "$PYTHON" - "$ARGUS" "$1" "$2" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import _bootstrap
from argus.gitsync import repair_refusal
repair_refusal.save_snapshot(Path(sys.argv[2]), Path(sys.argv[3]))
PY
}

# Exit 0 only when the run folder proves no stage started. Any other result, including
# an error, leaves the launch counted as a round.
repair_proven_refusal() {  # <run folder> <snapshot file>
  "$PYTHON" - "$ARGUS" "$1" "$2" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import _bootstrap
from argus.gitsync import repair_refusal
sys.exit(0 if repair_refusal.refused_by_proof(Path(sys.argv[2]), Path(sys.argv[3])) else 1)
PY
}

repair_launch() {
  local key="$1" task="$2" branch="$3" head="$4" launch quoted setting
  repair_worktree_add "$key" "$branch" \
    || { repair_refuse "$key" "$head" "the worktree for $branch could not be added"; return 1; }
  printf -v launch 'bash %q' "$SELF"
  for setting in "${ARGUS_CONFIG_ARGS[@]}"; do
    printf -v quoted ' %q' "$setting"
    launch="$launch$quoted"
  done
  printf -v quoted ' --repair-session %q %q %q' "$key" "$task" "$branch"
  launch="$launch$quoted"
  9>&- tmux_session_ensure \
    || { repair_refuse "$key" "$head" "the tmux session '$SESSION' could not be created"; repair_worktree_remove "$(repair_worktree "$key")"; return 1; }
  tmux_set_title "repair $key starting"
  9>&- tmux_phase_window_open "$launch" "$RUN_DIR/session-repair-$key.log" \
    || { repair_refuse "$key" "$head" "the tmux window did not open"; repair_worktree_remove "$(repair_worktree "$key")"; return 1; }
  tmux_phase_window_select
  log "launched repair $key in tmux '$SESSION' window 'phase'"
}

# The head commit of one branch, as the remote reports it. Empty when it cannot answer.
repair_remote_head() {
  "$CMD_GIT" -C "$REPO" ls-remote "$(repair_remote "$REPO")" "refs/heads/$1" 2>/dev/null \
    | R="refs/heads/$1" awk '$2 == ENVIRON["R"] { print $1; exit }'
}

# Stop the tick before new work. A read that failed leaves a pull request's state
# unknown, and an unknown state must never look like "no change" (SECURITY.md,
# rule 2). The next tick reads again.
repair_stop() {
  REPAIR_STOP=1
  log "repair: $1; no new work this tick, the next tick retries"
}

# The tick's repair step. $1 is the pending-review snapshot. A launched round
# sets PENDING_PUBLISHED, the tick's "no new work" signal, so the repair runs
# before any new work. A failed read sets REPAIR_STOP, which ends the tick the
# same way. While REPAIR_HOLD_LAUNCH is 1 (the phase window runs), the reads and
# notices still run, and no round starts.
repair_tick() {
  local rows pr branch draft key out rc msg notice cleared what pr_head waiting
  [ -n "${REPAIR_PIPELINE:-}" ] || return 0
  [ -z "${DRIVER_STUB_COORDINATION:-}" ] || return 0
  [ ! -f "$HALT" ] || return 0
  [ "${REPAIR_HOLD_LAUNCH:-0}" = 1 ] || repair_worktree_prune
  # A missing pipeline would spend every round and end in a false escalation.
  if [ ! -r "$REPAIR_PIPELINE" ]; then
    log_changed repair-pipeline "repair: cannot read $REPAIR_PIPELINE; no repair round starts"
    return 0
  fi
  rows="$(printf '%s' "$1" | "$PYTHON" -c 'import json, sys
for row in json.load(sys.stdin).get("awaiting_review", []):
    if row.get("pull_request") and row.get("branch"):
        print(row["pull_request"], row["branch"], "yes" if row.get("draft") else "no")')" \
    || { repair_stop "the pull request list could not be read"; return 0; }
  while read -r pr branch draft; do
    [ -n "$pr" ] || continue
    key="${pr%/}"; key="${key##*/}"
    pr_head="$(repair_remote_head "$branch")"
    [ -n "$pr_head" ] || { repair_stop "could not read the head of $branch for $pr"; continue; }
    rc=0
    out="$("$PYTHON" "$ARGUS/gitsync/repair_cli.py" "${ARGUS_CONFIG_ARGS[@]}" \
      --pull-request "$pr" --run-dir "$RUN_DIR" --head "$pr_head" \
      --attempts "$REPAIR_ATTEMPTS" --wait "$REPAIR_WAIT" --draft "${draft:-no}" \
      </dev/null)" || rc=$?
    if [ "$rc" -ne 0 ]; then
      what="$(selection_value read <<<"$out")"
      repair_stop "the ${what:-checks} of $pr could not be read (rc=$rc)"
      continue
    fi
    notice="$(selection_value notice <<<"$out")"
    [ -z "$notice" ] || notify "$notice"
    cleared="$(selection_value cleared <<<"$out")"
    [ -z "$cleared" ] || log "$cleared"
    # The first pull request that still needs the driver names the tick's wait.
    waiting="$(selection_value waiting <<<"$out")"
    if [ -n "$waiting" ] && [ -z "${WAITING_PR:-}" ]; then
      WAITING_PR="$key"; WAITING_STATE="$waiting"
    fi
    case "$(selection_value action <<<"$out")" in
      escalate) notify "$(selection_value message <<<"$out")" ;;
      unreadable)
        # The record stays unreadable on every tick, so the notice goes out once per message.
        msg="$(selection_value message <<<"$out")"
        [ "$(cat "$RUN_DIR/log-last-repair-record-$key" 2>/dev/null)" = "$msg" ] || notify "$msg"
        log_changed "repair-record-$key" "$msg" ;;
      repair)
        if [ "${REPAIR_HOLD_LAUNCH:-0}" = 1 ]; then
          log "repair $key waits: the phase window is running"
          continue
        fi
        # The round is counted before it launches. A round that cannot be counted never
        # launches. A launch refused before any agent runs is taken back on the next tick.
        "$PYTHON" "$ARGUS/gitsync/repair_cli.py" "${ARGUS_CONFIG_ARGS[@]}" \
          --pull-request "$pr" --run-dir "$RUN_DIR" --launched --head "$pr_head" \
          --attempts "$REPAIR_ATTEMPTS" --wait "$REPAIR_WAIT" </dev/null >/dev/null \
          || { log "repair $key: the round could not be counted; no round starts"; continue; }
        repair_launch "$key" "$(selection_value task <<<"$out")" "$branch" "$pr_head" </dev/null \
          || continue
        PENDING_PUBLISHED=$((PENDING_PUBLISHED + 1))
        return 0 ;;
    esac
  done <<<"$rows"
}

# The issue pull requests' repair step. A failed read holds new work only while its
# issue has attempts left; the other issues' repair checks still run. A listing that
# cannot run at all stops the tick.
repair_issue_reads() {
  local issue_rows held key text marker
  # A missing pipeline ends the step before the snapshot, which would spend one
  # gh read per issue run folder on a round that cannot start.
  if [ ! -r "$REPAIR_PIPELINE" ]; then
    log_changed repair-pipeline "repair: cannot read $REPAIR_PIPELINE; no repair round starts"
    return 0
  fi
  if ! issue_rows="$(issue_review_snapshot)"; then
    repair_stop "issue pull requests could not be listed"
    return 0
  fi
  # A notice goes out once per key: its text is kept in the run folder after the send,
  # so a tick that lists it again sends nothing. A crash before the send leaves the
  # notice listed, so the next tick sends it.
  while IFS=$'\t' read -r key text; do
    [ -n "$key" ] || continue
    marker="$RUN_DIR/log-last-notice-$key"
    if [ "$(cat "$marker" 2>/dev/null)" = "$text" ]; then continue; fi
    notify "$text"
    printf '%s' "$text" >"$marker"
  done < <(printf '%s' "$issue_rows" | "$PYTHON" -c 'import json, sys
for entry in json.load(sys.stdin).get("notices", []):
    print("\t".join(" ".join(str(entry[k]).split()) for k in ("key", "text")))')
  repair_tick "$issue_rows"
  held="$(selection_value held <<<"$issue_rows")"
  if [ -n "$held" ] && [ "$held" != "[]" ]; then
    REPAIR_STOP=1
    log_changed repair-held "repair: issue pull requests unread for $held; no new work this tick, the next attempt retries"
  fi
}

# The repair reads while the phase window runs. They record state and raise
# notices, but start no round: one active run stays the rule, and a round waits
# for the window to close.
repair_observe() {
  local pending
  [ -n "${REPAIR_PIPELINE:-}" ] && [ -z "${DRIVER_STUB_COORDINATION:-}" ] || return 0
  REPAIR_STOP=0
  REPAIR_HOLD_LAUNCH=1
  if [ "${WORK_SOURCE:-phases}" = issues ]; then
    repair_issue_reads
  elif pending="$(pending_review_snapshot)"; then
    repair_tick "$pending"
  else
    repair_stop "publication receipts could not be read, so no pull request's checks were read"
  fi
  REPAIR_HOLD_LAUNCH=0
  return 0
}

# One repair round, inside the phase window. It runs the repair pipeline in the
# round's worktree, pushes the agent's commit to the pull request branch (never
# force; a moved branch rejects the push), and removes the worktree.
# Bring a repair round's checkout up to its base before the repair agent starts.
# Sets BASE_SYNC_STATE to clean, conflict, or failed. On a conflict, BASE_SYNC_NOTE
# tells the agent to finish the merge that git left in progress.
base_sync_repair() {  # <key> <worktree> <branch>
  local key="$1" wt="$2" branch="$3" out rc=0 line
  BASE_SYNC_STATE=failed BASE_SYNC_NOTE=""
  rm -f "$RUN_DIR/repair-$key.base"
  out="$("$PYTHON" "$ARGUS/gitsync/base_sync_cli.py" "${ARGUS_CONFIG_ARGS[@]}" \
    --repo "$wt" --pr-branch "$branch" 2>&1)" || rc=$?
  while IFS= read -r line; do
    if [ -n "$line" ]; then log "repair $key: $line"; fi
  done <<<"$out"
  case "$rc" in
    0) BASE_SYNC_STATE=clean ;;
    3)
      BASE_SYNC_STATE=conflict
      BASE_SYNC_NOTE="A merge of the base into this branch stopped on text conflicts. Run git status, resolve the conflicted files, and commit the merge before the other work. " ;;
  esac
  # A failed check keeps its first line, so the Needs You notice can name it.
  if [ "$BASE_SYNC_STATE" = failed ]; then
    head -n 1 <<<"$out" >"$RUN_DIR/repair-$key.base"
  fi
}

run_repair_session() {
  local key="$1" task="$2" branch="$3" wt saves start rc=0 prior_state fresh_args=() head base_line
  local folder before_file after
  wt="$(repair_worktree "$key")"
  # The head the launch was made on: the branch as the launch fetched it.
  head="$("$CMD_GIT" -C "$REPO" rev-parse -q --verify "refs/remotes/$(repair_remote "$REPO")/$branch" 2>/dev/null || true)"
  trap 'rm -f "$PIDFILE"; exit 130' HUP INT TERM
  printf '%s\n' "$$" >"$PIDFILE"
  tmux_set_title "repair $key running"
  if ! cd "$wt"; then
    repair_refuse "$key" "$head" "its worktree is missing"
  else
    # The start of the round, before the agent launches (belief 10): the branch is
    # brought up to its base first, so the agent never starts on a stale branch.
    start="$("$CMD_GIT" -C "$wt" rev-parse HEAD 2>/dev/null)"
    base_sync_repair "$key" "$wt" "$branch"
    if [ "$BASE_SYNC_STATE" = failed ]; then
      base_line="$(head -n 1 "$RUN_DIR/repair-$key.base" 2>/dev/null || true)"
      repair_refuse "$key" "$head" "the base check failed${base_line:+: $base_line}"
    else
      # Every round of one pull request shares this run folder. glide refuses a finished
      # run unless --fresh starts it over, so a later round restarts it as glide_run_once
      # does for a phase. glide archives the folder first, so the earlier round's evidence stays.
      prior_state="$(terminal_state_of_file "$RUN_DIR/repair-$key/run.json")"
      if [ -n "$prior_state" ]; then
        fresh_args=(--fresh)
        log "repair $key run is terminal ($prior_state); restarting it with --fresh"
      fi
      folder="$RUN_DIR/repair-$key"
      before_file="$RUN_DIR/repair-$key.before.json"
      repair_snapshot "$folder" "$before_file" >/dev/null 2>&1 || true
      # The pipeline's hooks read the configuration file this driver loaded.
      # The stage folder under the run state is glide's temporary folder, as in a phase run:
      # the caller's TMPDIR may be mounted noexec.
      mkdir -p "$RUN_DIR/stage-tmp"
      ARGUS_CONFIG_FILE="$ARGUS_CONFIG_FILE" ARGUS_GIT="$CMD_GIT" TMPDIR="$RUN_DIR/stage-tmp" \
        BUN_TMPDIR="$RUN_DIR/stage-tmp" "$CMD_GLIDE" run --pipeline "$REPAIR_PIPELINE" \
        "${fresh_args[@]+"${fresh_args[@]}"}" \
        --input "repair_id=$key" --input "repair_task=$BASE_SYNC_NOTE$task" || rc=$?
      after="$("$CMD_GIT" -C "$wt" rev-parse HEAD 2>/dev/null)"
      if [ "$rc" -ne 0 ] && repair_proven_refusal "$folder" "$before_file"; then
        # glide's startup failed and the run folder shows no stage started: no agent ran.
        repair_refuse "$key" "$head" "glide refused its startup with rc=$rc before any stage"
      elif [ "$rc" -ne 0 ]; then
        log "repair $key: the run ended with rc=$rc; the round is counted and this round pushes nothing"
      elif repair_pushed "$wt" "$after"; then
        # The remote has HEAD. A HEAD that moved during the round was committed and pushed by it.
        if [ "$after" = "$start" ]; then
          log "repair $key: the run made no commit; nothing pushed to $branch"
        else
          log "repair $key: the round pushed its commit ${after:0:7} to $branch; the next tick reads the new checks"
        fi
      elif "$CMD_GIT" -C "$wt" push --quiet "$(repair_remote "$REPO")" "HEAD:refs/heads/$branch" >/dev/null 2>&1; then
        log "repair $key: pushed to $branch; the next tick reads the new checks"
      else
        log "repair $key: could not push to $branch (rc=$?)"
      fi
    fi
    cd "$REPO" || true
    # A round whose base check failed ran no agent, so there is no repair work to save.
    saves=agent
    [ "$BASE_SYNC_STATE" != failed ] || saves=none
    repair_worktree_remove "$wt" "$saves" || true
  fi
  tmux_set_title "repair $key done (rc=$rc)"
  rm -f "$PIDFILE"
  exit 0
}
