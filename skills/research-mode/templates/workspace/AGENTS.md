# Research Space Operating Guidance

This workspace hosts reproducible scientific research managed with **rstack**. A project's own `README.md` and `AGENTS.md` outrank this file.

## Start here

| I want to | Use |
|---|---|
| Set up research defaults and models | `/t3-rstack:setup-research` |
| Start a research project, or add rstack to one | `/t3-rstack:init projects/<name>` |
| Do research work (literature, design, analysis, writing) | `/t3-rstack:research-mode` (reads the project's `state` and picks the playbook) |
| Read one paper, or build project understanding | `/t3-rstack:learn-mode` or `/t3-rstack:research-mode` (Inquiry) |
| Maintain cross-project lab protocols | `/t3-rstack:wiki-mode` |
| Design a workflow no playbook covers | `/t3-rstack:figure-it-out` |

## Layout

| Path | What it is |
|---|---|
| `projects/<name>/` | One research project. Holds its own `README.md` (`state:`), `AGENTS.md`, and `CLAUDE.md` |
| `literature-knowledge/` | Cross-project lab wiki: shared protocols, methods, and instrument notes |
| `tools/` | Workspace-local tools and virtual environments (documented in `tools/README.md`) |
| `research-profile.md` | User research defaults written by `/t3-rstack:setup-research` |

## Research projects (rstack)

- A project's state is the `state:` line in its `README.md`: `explore`, `design`, `analysis`, `write`, `closed` (each report under `docs/reports/<question>/README.md` may also advance its own `state:`). Work must fit the state; advance only at an approved gate.
- `docs/rstack/tasks.md` (`Phase > Goal > Task`) is the source of truth for tasks; `docs/rstack/README.md` holds the synced task and inbox blocks.
- Raw is what came in and is never edited: `data/raw/` (once sealed), `docs/inputs/`, `docs/literature-review/papers/*/annotations.md`, and filed deep-research reports. Derived work goes in `analysis/` or `literature-knowledge/`, with a script or a source behind every number.
- Every claim about a paper carries its source and page. Statements carry an understanding label (`[user]`, `[assistant]`, `[source-checked]`, `[verified: cite]`); claims use `[source-checked]` or above.
- Long or unattended work keeps a decision trail in `docs/rstack/decisions.tsv`.

## Data protection

- All raw empirical data in `projects/*/data/raw/` is immutable.
- Never invent measurements, parameters, thresholds, fits, metadata, or citations. Write `TODO: unknown` and name an owner.
- Pause before irreversible steps: deleting or overwriting raw data or a submitted manuscript, sending messages, spending money, or publishing.
- Passing code tests does not establish scientific acceptance. The researcher decides that at the gates.
