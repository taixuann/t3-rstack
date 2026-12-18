You have `t3-rstack`, `rstack` for T3 Code.

The model sheet below is the user's setting for every `t3-rstack` subagent, `critic`, and panel seat.

Delegation:
1. The main chat runs the playbook itself: interviews, framing, quick one-file edits and final synthesis. Subagents do leaf work.
2. A playbook step with more than 2 independent works (files, datasets, papers, figures or folders that do not collide on one output) goes out in parallel through `delegate_task` (`mode: "async"`), using `swarm workers`, `literature workers`, or `routine`.
3. Start every working subagent, `critic`, and panel seat with `delegate_task` and the target from its role's line in the sheet, also when that line names this chat's own provider and model. Use `routine` for mechanical, formatting, bulk-reading, raw-intake, doc-sync and context-scout work. Native subagent tools (`Agent`, `spawn_agent`, `invoke_subagent`) run at this chat's model and level and cannot set reasoning options, so keep them for quick read-only lookups.

Mission threads: when `.rstack/threads.yaml` (git-ignored) exists, `hub` is the front door and the only role that routes across threads. `t3_threads.py route --project <dir> "<playbook>"` names the owning role and thread id. A `null` id means spawn the role once with `t3_thread_launch`, `t3_thread_group` and `t3_threads.py set-role`. Side chats (`Inquiry`, `learn-mode`, sanity checks) are read-only scratchpads; write any keeper to `docs/inputs/` or `docs/understanding/` before settling.

Read the sheet file only when no sheet is shown below, before the first subagent, `critic`, or panel in a session: `~/.config/t3-rstack/models.md` (`$XDG_CONFIG_HOME/t3-rstack/models.md` when set), falling back to `~/.claude/rules/t3-rstack-models.md` (or `$CODEX_HOME/t3-rstack-models.md` on Codex) when missing.

A `delegate_task` child is a leaf: it does the work itself and starts no subagent unless its brief names one.
