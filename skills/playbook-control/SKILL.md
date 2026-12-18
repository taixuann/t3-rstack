---
name: playbook-control
description: "Meta-control router for designing, fixing, upgrading, model-checking, and authoring rstack workflows, playbooks, and skills. Routes to figure-it-out, correct, reflect, statechart, or authoring-a-skill + skill-creator based on the user's goal. Use for /playbook-control or meta-level workflow governance."
---

# Playbook control

Meta-layer governance for `rstack`, separate from running scientific phases in `research-mode`. Direct shortcuts (`/figure-it-out`, `/correct`, `/reflect`, `/statechart`, `/skill-creator`) remain available anytime; use `/playbook-control` when deciding which meta-action fits the situation.

## Route by goal

| Goal | Route to | What it produces |
|---|---|---|
| Task matches no existing playbook, or needs a bespoke auditable workflow | `figure-it-out` | A framed, hypothesis-driven workflow with `show-me-your-work` trail and verification predicate |
| Agents keep repeating the same mistake | `correct` | Structural fix (folder/schema/check script/test) + rule table entry; proved against a past mistake |
| Upgrade, simplify, or retire playbooks/skills from how a session went | `reflect` | 3-reviewer + synthesizer audit routed to edits in the canonical `rstack` repo |
| Verify phase transitions, gates, or a stateful workflow against deadlocks/invariants | `statechart` | TLA+ / TLC model check (`docs/references/statechart/`) + shortest bug path or Mermaid statechart |
| Create or edit a skill or playbook | `references/authoring-a-skill.md` + `skill-creator` | Reuse-first sourcing ladder (bundled → installed → upstream → write), then verification gate |

## Mandatory Verification & Impact Gate

Before declaring any `playbook-control` change done (`correct`, `reflect`, `figure-it-out`, `statechart`, or skill/playbook edits):

1. **Root README and manifests:** `README.md` at the plugin repo root (`t3-rstack` / `rstack`) is the front page and must match the folders. `scripts/check_plugin.py` enforces the mechanical part: the counts in the intro, every playbook named in the parts table, the project tree against `skills/research-mode/references/layout.md`, `init_project.py` and `check_layout.py`, the tool table against `tools.yaml`, and every `upstream:` or `adapted-from:` repo in a skill's front matter named in the Credits or `LICENSE`. By hand, read the parts table, Install and Get started against what you changed. When you add a user-facing folder, script, tool or playbook (for example `dashboard/`), add it in the same change to `layout.md`, the README tree, `docs/guide/README.md` and `tools.yaml`. Also verify all four plugin manifests stay in sync (`plugin.json` for Hermes, `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `.antigravity-plugin/plugin.json`) plus workspace `AGENTS.md` / `CLAUDE.md`.
2. **`docs/` sync:** Check `docs/README.md`, `docs/guide/`, `docs/bots/`, and `docs/references/` (including `playbooks.md` and `docs/references/statechart/` TLA+ models when phase transitions change).
3. **Cross-file blast radius & principles:** Search the plugin repo (`rg`) for every renamed, moved, or removed skill, playbook, or file path across `scripts/`, `templates/`, and `references/` so no stale references remain. For any edited or new playbook, verify it declares `Specific principles:` (or `none (general only)`) alongside the general principles in `skills/research-mode/SKILL.md`, and that every `principle-*` resolves in `skills/research-mode/principles/`.
4. **Prove the check can fail (from `pstack` verification principles):** Whenever you add a new check, rule, or `Done when` gate, prove it fails on a real past mistake or temporary scratch break before confirming it passes, and prefer **synthetic known-answer tests** for calculation/script checks (so wrong formulas or units fail even when outputs look plausible). Always run `python3 scripts/check_plugin.py` (from the plugin root) and `claude plugin validate .` (or `rstack`), then sync to the host's installed plugin copy (e.g., `~/.gemini/config/plugins/t3-rstack/` or `~/.gemini/config/plugins/rstack/`, or via `bash scripts/install.sh`; never edit `~/.claude/plugins/cache/` or a host plugin cache directly).
