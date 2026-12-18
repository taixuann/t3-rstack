<EXTREMELY_IMPORTANT>
You have `t3-rstack`, `rstack` for T3 Code.

The model sheet below is the user's setting for every `t3-rstack` subagent, `critic`, and panel seat.

**3-tier delegation policy:**
1. **Main chat stays coordinator:** interviews, framing, quick 1-file edits, and final synthesis stay in the main chat. Never spawn a subagent to run the playbook itself.
2. **Automatic parallel fan-out (> 2 independent works):** whenever a playbook step has more than 2 independent works (independent files, datasets, papers, figures, or folders that do not collide on one output), automatically delegate them in parallel via `delegate_task` (`mode: "async"`) using `swarm workers`, `literature workers`, or `routine` from the model sheet instead of executing them sequentially in the main chat.
3. **Role-matched single or panel delegation:** start every working subagent, `critic`, and panel seat with `delegate_task` and the target from its role's line (`analysis and code`, `hardest analysis`, `judgment and prose`, `critics`, `literature workers`, `routine`, `swarm workers`, `arena runners`, `arena cross-judge pool`, `interrogate reviewers`), also when that line names this chat's own provider and model. Use `routine` for mechanical, formatting, bulk-reading, raw-intake, doc-sync, and context-scout work. Native subagent tools (`Agent`, `spawn_agent`, `invoke_subagent`) run at this chat's model and level and cannot set reasoning options, so keep them for quick read-only lookups.

**Project mission-thread routing (5 roles + side chats):** check `.rstack/threads.yaml` (git-ignored) and route by playbook owner:
- `hub` (front door, stays in hub): `Report init`, `Project admin`, `Brainstorming`, `Literature review`, `Inquiry`, `Custom view`.
- `lab_docs` (wet-lab & bench records): `Experimental design`, `Experiment log`, `Raw intake`.
- `lab_analysis` (code, stats, figures): `Analysis plan / run / review / reconcile`, `Package results`.
- `writing` (manuscripts & talks): `Paper preparation / writing / critique / reconcile / package`, `Presentation`, `Peer review`, `Reviewer response`.
- `playbook_control` (global `rstack` / `t3-rstack` governance): `playbook-control`, `correct`, `reflect`, `statechart`, `skill-creator`.
- **Side / BTW chats:** ephemeral read-only/exploratory scratchpads (`Inquiry`, `learn-mode`, sanity checks) that keep mission threads clean; write any keeper to `docs/inputs/` or `docs/understanding/` before settling.
- **Loop guard:** only `hub` routes across mission threads (`t3_thread_send` or lazy `t3_thread_launch` + `t3_thread_group` + `t3_threads.py set-role`). Owning mission threads run their playbooks and delegate leaf work via `delegate_task` using the model sheet below.

Read the sheet file only when no sheet is shown below, before the first subagent, `critic`, or panel in a session: `~/.config/t3-rstack/models.md` (`$XDG_CONFIG_HOME/t3-rstack/models.md` when set), falling back to `~/.claude/rules/t3-rstack-models.md` (or `$CODEX_HOME/t3-rstack-models.md` on Codex) when missing.

A `delegate_task` child is a leaf: it does the work itself and starts no subagent unless its brief names one.
</EXTREMELY_IMPORTANT>
