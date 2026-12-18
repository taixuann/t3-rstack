### Project admin

Phase: any. Keeps a project's documents, tasks, Todoist mirror, decisions, and phase/aspect readiness in order, and gives a bot the brief for one phase. It is the only writer of `README.md`, `docs/rstack/README.md`, `AGENTS.md`, `CLAUDE.md`, and `docs/rstack/tasks.md` (templates live in `templates/project/`). Read `references/layout.md` first; it says where everything lives.

**Root vs control split:**
- Root `README.md` is a **clean 1-screen scientific cover sheet only**: `state:` front matter, Aim, Active Reports (linking to `docs/reports/<question>/README.md`), Quick Links, and State History. Keep no `Understanding` table, no inline hypotheses/evidence blocks, no manual `TODO: unknown` inbox, no task backlog, and no exit-gate checklists there.
- `docs/rstack/README.md` holds the Aspect Checklist, **all phase exit-gate checklists**, the computed inbox (`<!-- inbox:start -->` ... `<!-- inbox:end -->`), and the synced task block (`<!-- tasks:start -->` ... `<!-- tasks:end -->`), refreshed together by `scripts/sync_readme_tasks.py <project>`.

**Two levels of work:**
- **Routine record-keeping (default after any decision or playbook):** append decisions to `docs/rstack/decisions.tsv`, update `docs/reports/<question>/README.md` (`state:` and status), update `docs/rstack/README.md` (Aspect Checklist + report phase table), update `docs/rstack/tasks.md` (plus Todoist when tasks change), and run `scripts/sync_readme_tasks.py <project>`.
- **Milestone / Phase admin (when changing phase or project docs):** run `Exit review`, refresh `README.md` / `AGENTS.md` / `CLAUDE.md`, sync Todoist sections, and run `scripts/check_layout.py <project>`.

Pick the job, then read the one reference it names:

| Job | When | Read |
|---|---|---|
| Tasks (advisor) | Any time, asked or not: reads Todoist and the project, advises on arrangement, records decisions in `docs/rstack/`. Also when the user changes tasks | `references/admin/tasks.md` |
| Docs | Write or refresh README, AGENTS, CLAUDE; the first write is done by the **init** skill | `references/admin/docs.md` |
| Exit review | A phase is about to end | `references/admin/exit-review.md` |
| Brief | A bot is assigned a phase, or a session starts cold | `references/phases/<phase>.md` |
| Change phase | The exit review passed and the user approved | below |

**Task principles.** One task per outcome. A chain (Before, Steps, Done when, After) goes in the task's `Detail:` lines and its Todoist description, never in extra tasks or deeper levels. Dates, deadlines and reminders are the user's; a step waiting on something the user does not control gets none. Details and the check: `references/admin/tasks.md`.

**Phase brief.** `references/phases/<phase>.md` holds, for one phase: the entry check, the playbooks in order, what each reads and writes (rows of `layout.md`), the exit-gate angles, the starting tasks, and what done means. A bot given a phase reads that file, then the playbooks in order, and stops at the gate.

**Change phase.**
1. Run the exit review for the current phase and clear its blocking tasks.
2. Confirm the exit with the user. Never advance without it. Moving backwards is allowed; log the reason.
3. Set `state` and `updated` in `README.md` (old names `progressing` and `ready-for-publish` still read as `analysis` and `write`). Add the State History row.
4. Give the phase's new documents `phase: <new-phase>` in their front matter; create `docs/rstack/reviews/` for the exit review when needed.
5. Ask the Tasks job for the new `## Phase:` section, seeded from the phase file's starting tasks and tailored to the project. The old section stays as its record.
6. Add the new phase's line to `docs/rstack/README.md` and sync both inbox and task blocks (`scripts/sync_readme_tasks.py <project>`).
7. Run `scripts/check_layout.py <project>` and tell the user about any unknown folder. Never move one.

**Keeping records.** Besides the tasks, project-admin keeps the records in step with the work: `docs/rstack/` documents and `reviews/`, `decisions.tsv` rows, the README state, task block and Contents, and each question's `docs/reports/<question>/README.md` (its status and its table of analyses, papers and talks). It records only what the user decided or what a file shows; its own judgment is shown first. A decision or interpretation the user states in chat also goes to `docs/inputs/` as `<date>_result-thought_<slug>.md` (`voice: user`, `source: chat`), and its `decisions.tsv` row cites that file in its evidence column.

Other skills: `interrogate` (exit review adversaries), `setup-research` (reports missing external skills and tools, with install steps).

**T3 Mission Threads.** On T3 Code, a project uses the 5-role routing model (`roles.hub`, `roles.lab_docs`, `roles.lab_analysis`, `roles.writing` grouped in one `t3_thread_group`, plus shared/optional global `roles.playbook_control`, optional per-report threads, and ephemeral side/BTW scratchpads; only `roles.hub` routes across mission threads). The local, git-ignored mapping lives at `.rstack/threads.yaml` and is managed with `scripts/t3_threads.py` (`python3 {scripts}/t3_threads.py show --project .` / `check --project .`). Before sending cross-thread work (`t3_thread_send`) or launching a role/report thread (`t3_thread_launch` + `t3_thread_group`), read `references/t3-threads.md` and run `python3 {scripts}/t3_threads.py check --project .` to verify `.rstack/threads.yaml` is valid and git-ignored.

**Reply:** what changed, what remains unknown, and the questions you need answered to fill it.

## Done when

Checked by `scripts/verify_playbook.py` (start it with `start project-admin`). Items: layout check passes and a new `decisions.tsv` row.

- cmd python3 {scripts}/check_layout.py .
- decision
