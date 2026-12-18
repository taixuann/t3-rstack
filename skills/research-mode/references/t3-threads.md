# T3 Mission Threads

On T3 Code, a research project maps onto a small set of persistent top-level threads grouped under one project group, instead of one sprawling chat or dozens of untracked threads. A project stores its local mapping in `<project>/.rstack/threads.yaml`, managed by `skills/research-mode/scripts/t3_threads.py`.

## The 5-role mission-thread pattern

Each project keeps up to four project-scoped role threads plus one shared workspace-level governance thread (5 roles total):

| Role | Scope | Owns |
|---|---|---|
| `hub` | Project | Front door: project state (`README.md`, `docs/rstack/README.md`), `Project admin`, `Report init`, `Brainstorming`, `Literature review`, `Inquiry`, `Custom view`, `tasks.md` / Todoist sync, phase gates, and routing work across specialist threads |
| `lab_docs` | Project | Wet-lab & bench records: `Experimental design`, `Experiment log`, `Raw intake` |
| `lab_analysis` | Project | Code, stats, and figures: `Analysis plan`, `Analysis run`, `Analysis review`, `Analysis reconcile`, `Package results` |
| `writing` | Project | Manuscripts & talks: `Paper preparation`, `Paper writing`, `Paper critique`, `Paper reconcile`, `Paper package`, `Presentation`, `Peer review`, `Reviewer response` |
| `playbook_control` | Global / workspace | Meta-workflow governance (`playbook-control`, `correct`, `reflect`, `statechart`, `skill-creator`); one thread can be referenced across multiple projects |

- **Side / BTW chats:** ephemeral read-only or exploratory scratchpads (`Inquiry`, `learn-mode`, sanity checks) that keep mission threads clean; persist any keeper note to `docs/inputs/` or `docs/understanding/` before settling.
- **Loop guard:** only `hub` routes across mission threads (`t3_thread_send`, or lazy `t3_thread_launch` + `t3_thread_group` + `t3_threads.py set-role`). Owning mission threads run their playbooks and delegate leaf work via `delegate_task`.

Optional per-report threads live under `reports:` (`<slug>: <threadId>`). Open one only when a single question folder (`docs/reports/<slug>/`) grows large enough to need its own context window.

Use `delegate_task` for ephemeral subagents, `critic` runs, and panels inside a turn. Use mission threads for long-lived, role-scoped project continuity across sessions.

## T3 thread grouping (`t3_thread_group`)

Threads that share a group UUID appear under one collapsible project group in T3 Code across projects and machines.

1. Inspect existing groups with `t3_thread_list` so you reuse the project's group UUID when one already exists.
2. Otherwise generate a new UUID and a short project/topic name, then attach each project thread with `t3_thread_group`:
   - `action: "group"`
   - `group: { id: "<uuid>", name: "<group name>" }`
   - Omit `threadId` to group the current thread, or pass `threadId` for another thread.
3. A thread already belonging to a different group must call `t3_thread_group` with `action: "ungroup"` before joining the project group.
4. Record `environment_id`, `group.id`, and `group.name` in `.rstack/threads.yaml` with `t3_threads.py init`.

## Cross-thread delegation (`t3_thread_launch` and `t3_thread_send`)

- **Create a missing role or report thread (`t3_thread_launch`):**
  1. Call `t3_thread_launch` with a clear `title` (plus `projectId`, optional `message`, and `workspaceStrategy` if an isolated worktree is needed).
  2. Attach the returned thread to the project's group using `t3_thread_group` (`action: "group"`).
  3. Record its `threadId` in `.rstack/threads.yaml` via `t3_threads.py set-role` or `t3_threads.py set-report`.
- **Send work to an existing registered thread (`t3_thread_send`):**
  1. Look up the target thread ID with `python3 skills/research-mode/scripts/t3_threads.py get --project <dir> <role-or-report>`.
  2. Call `t3_thread_send` with `threadId` (and `environmentId` from `threads.yaml` when targeting a linked environment), `message`, and `mode` (`"auto"` to start idle or queue/steer, `"queue"` for a new turn, `"steer"` between tool calls, or `"restart"` to interrupt and restart).
  3. Inspect or await the result with `t3_thread_read` or `t3_thread_wait`, and cite threads in replies using their `link` verbatim.

## Local registry (`.rstack/threads.yaml`)

Schema:

```yaml
schema_version: "1.0"
environment_id: "<id>"
group:
  id: "<uuid>"
  name: "<group name>"
roles:
  hub: "<threadId or null>"
  lab_docs: "<threadId or null>"
  lab_analysis: "<threadId or null>"
  writing: "<threadId or null>"
  playbook_control: "<threadId or null>"
reports: {}
```

CLI (`skills/research-mode/scripts/t3_threads.py`):

```bash
python3 skills/research-mode/scripts/t3_threads.py init --project <dir> --env-id <id> --group-id <gid> --group-name "<name>"
python3 skills/research-mode/scripts/t3_threads.py set-role --project <dir> <role> <thread-id>
python3 skills/research-mode/scripts/t3_threads.py set-report --project <dir> <slug> <thread-id>
python3 skills/research-mode/scripts/t3_threads.py get --project <dir> <role-or-report>
python3 skills/research-mode/scripts/t3_threads.py show --project <dir>
python3 skills/research-mode/scripts/t3_threads.py check --project <dir>
```

## Why `.rstack/threads.yaml` must stay git-ignored

- `threadId`, `environment_id`, and T3 group UUIDs identify threads inside one user's local T3 Code state on one machine.
- Committing `.rstack/threads.yaml` leaks local environment/thread identifiers, creates merge conflicts across collaborators or machines, and points another machine at unreachable or wrong threads.
- Keep `.rstack/` (or at minimum `.rstack/threads.yaml`) in `.gitignore`. `t3_threads.py check --project <dir>` validates the schema and exits non-zero whenever `.rstack/threads.yaml` sits inside a git repository without being git-ignored (or if it is tracked in the git index).
