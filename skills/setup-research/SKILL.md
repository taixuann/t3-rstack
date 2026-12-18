---
name: setup-research
description: "Set up the user's research defaults and, optionally, which models rstack uses per role. Use for /setup-research, 'set up research mode', 'configure my research preferences', changing citation style, journals, statistics defaults, slide template, or model choices, or when research-mode finds no research-profile.md. Writes research-profile.md in the research-space root and ~/.config/t3-rstack/models.md on T3 Code (or ~/.claude/rules/rstack-models.md on non-T3 hosts)."
---

# Setup research

In Hermes, read `skills/research-mode/references/hermes-adapter.md` once per session first. It maps the Claude Code names below to Hermes tools.

Two outputs. The profile says how THIS user works. The model rule says which model each role uses.

## 0. Workspace bootstrap

Before configuring the profile, check whether the workspace root already has `projects/`, `literature-knowledge/`, and `AGENTS.md`. If any of them is missing, ask the user whether to scaffold the workspace layout and run:

```bash
python3 ../research-mode/scripts/init_workspace.py <dir>
```

The script never overwrites existing files and skips anything already present.

## 1. Profile

1. Look for `research-profile.md` in the research-space root. If it exists, show it and ask what to change instead of starting over.
2. Ask one question at a time, recommended option first. Cover: field and typical study types; citation style and reference manager; target journals and format needs; statistics defaults (alpha, preferred tests, frequentist vs Bayesian, effect-size reporting, Python or R); preregistration habit; figure conventions (palette, font, size, format); slide and poster template and talk lengths; writing voice (person, tense, spelling); when the agent should ask versus decide.
3. Write `research-profile.md` as short bullet sections, one line per decision, with a date. Never write credentials, API keys, or personal identifiers.

## 2. Models (optional)

Ask whether to set models now. If no, say every role keeps its default (or session model on non-T3 hosts) and stop.

### On T3 Code (when `orchestrator_capabilities` or `acp-mcp-call` is available)

Write `~/.config/t3-rstack/models.md` (`$XDG_CONFIG_HOME/t3-rstack/models.md` when set), one per machine.

1. **Detect available models.** Call `orchestrator_capabilities`, or `acp-mcp-call orchestrator_capabilities '{}'` where T3 tools are deferred. A target is valid only when its provider instance has `canRunChildTask: true` and lists the model. Note each provider's option IDs and values (`effort` on Claude, `reasoningEffort` on Codex and Grok, `thought_level` on Antigravity). Never write a target not returned there. `inherit-parent` and `auto` are always valid.
2. **Load current state.** Read `~/.config/t3-rstack/models.md` (`$XDG_CONFIG_HOME/t3-rstack/models.md` when set) if it exists; otherwise check `~/.config/rstack/models.md` (`$XDG_CONFIG_HOME/rstack/models.md` when set) or the host config fallback (`$CLAUDE_CONFIG_DIR/rules/rstack-models.md` or `~/.claude/rules/rstack-models.md` on Claude Code, `$CODEX_HOME/rstack-models.md` or `~/.codex/rstack-models.md` on Codex), or start from the defaults in `models.json` at the plugin root (the canonical sheet in step 6). When migrating a non-T3 sheet, drop values without `<providerInstanceId>/<modelId>` and any `default effort` line.
3. **Ask for a budget.** Ask a structured multiple-choice question with these three options, naming the current `# budget` if set or noting that `large` matches the defaults:
   - `large - xhigh reasoning`
   - `medium - high reasoning`
   - `small - medium reasoning`
4. **Apply the ladder.** Adjust each role's target reasoning level on the ladder `xhigh` > `high` > `medium` > `low`: `large` keeps the role's default effort, `medium` lowers it one step, and `small` lowers it two steps (never above `xhigh`, floor at `low`). Keep user-changed roles by provider, family, list, or alias (`inherit-parent`, `auto`), updating concrete entries to the role's target (or the provider's highest supported value at or below it). Never write `fastMode` on Opus 5.5 or Fable 5.2.
5. **Confirm all 10 roles and session hook.** Show all 10 roles (`analysis and code`, `hardest analysis`, `judgment and prose`, `critics`, `literature workers`, `routine`, `swarm workers`, `arena runners`, `arena cross-judge pool`, `interrogate reviewers`), marking any entry absent from `orchestrator_capabilities` as needing a choice, and let the user accept or change roles. `routine` covers smaller, faster execution for mechanical, formatting, bulk-reading, raw-intake, doc-sync, and context-scout tasks (including automatic parallel fan-out when a playbook step has more than 2 independent works). Panel roles (`arena runners`, `interrogate reviewers`) spawn one subagent per entry and, along with `arena cross-judge pool`, require at least two model families among concrete targets (`claude-fable-*` counts as its own family `claude-fable`; `inherit-parent` and `auto` do not count toward family diversity). `arena cross-judge pool` picks one judge from a vendor other than the parent's in list order (Fable and other Claude models share one vendor; `inherit-parent`/`auto` never judges). Ask whether t3-rstack's SessionStart hook should inject T3 routing context and the model sheet into new T3 chats (`session hook: on` or `session hook: off`).
6. **Validate and write.** Write the candidate to a temp file and save `orchestrator_capabilities` (adding any omitted candidate or default models returned by `search`) as `{"providers": [...]}` to `<catalog.json>`. Run `node <plugin root>/skills/setup-research/scripts/t3-sheet.mjs <candidate> <catalog.json>` and fix every problem it reports (if `node` is unavailable, verify manually against the catalog and say so). Overwrite `~/.config/t3-rstack/models.md` (`$XDG_CONFIG_HOME/t3-rstack/models.md` when set), creating its directory and resolving symlinks with `realpath`. Canonical sheet with defaults:

```markdown
# t3-rstack model configuration (T3). One line per role. Delete a line to fall back to the skill default.
# `inherit-parent` or `auto` as a value: the role runs on the parent chat's model (`delegate_task` omits `target`). Alias entries in a panel list still count toward its fan-out.
# defaults: 1
# budget: large (xhigh)
analysis and code: claudeAgent/claude-opus-5-5 effort=high
hardest analysis: claudeAgent/claude-opus-5-5 effort=xhigh
judgment and prose: claudeAgent/claude-opus-5-5 effort=xhigh
critics: claudeAgent/claude-opus-5-5 effort=xhigh
literature workers: claudeAgent/claude-opus-5-5 effort=high
routine: claudeAgent/claude-sonnet-5-5 effort=medium
swarm workers: claudeAgent/claude-opus-5-5 effort=high
arena runners: claudeAgent/claude-fable-5-2 effort=high, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
arena cross-judge pool: claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
interrogate reviewers: claudeAgent/claude-fable-5-2 effort=high, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
session hook: on
```

### Project thread grouping (T3 Code, optional)

For a project on T3 Code, initialize its local git-ignored thread registry at `<project>/.rstack/threads.yaml` so its `hub`, `lab_docs`, `lab_analysis`, and `writing` mission threads share one `t3_thread_group` UUID (with optional shared `playbook_control` across projects; see `../research-mode/references/t3-threads.md`):

1. Check `t3_thread_list` for an existing project group UUID, or generate a new UUID and attach the active thread via `t3_thread_group` (`action: "group"`).
2. Ensure `.rstack/` (or `.rstack/threads.yaml`) is in the project's `.gitignore`, then run:

```bash
python3 ../research-mode/scripts/t3_threads.py init --project <dir> --env-id <id> --group-id <gid> --group-name "<name>"
python3 ../research-mode/scripts/t3_threads.py check --project <dir>
```

### On non-T3 hosts (Claude Code standalone, Hermes, etc.)

1. Ask for a budget with AskUserQuestion: `unlimited` (max reasoning), `large` (xhigh), `medium` (high), `small` (medium). The effort value for each role starts from this.
2. Show the roles with defaults and ask whether to accept or change specific ones. Valid values are `opus`, `sonnet`, `haiku`, `fable`, or `inherit-parent` (omit `model`), each with the budget's effort.
3. Write `~/.claude/rules/rstack-models.md` (or `$HERMES_HOME/rstack-models.md` in Hermes), overwriting the whole file. No frontmatter. Shape:

```
# rstack model configuration. One line per role. Delete a line to fall back to the session model.
# budget: large (xhigh)
analysis and code: sonnet xhigh
hardest analysis: opus xhigh
judgment and prose: opus xhigh
critics: opus xhigh
literature workers: sonnet xhigh
routine: haiku high
swarm workers: sonnet xhigh
arena runners: opus xhigh, sonnet xhigh
arena cross-judge pool: opus xhigh, sonnet xhigh
interrogate reviewers: opus xhigh, sonnet xhigh
```

A panel role's list sets the fan-out: one subagent per entry.

## 3. External skills and tools

Report what is missing and how to get or update it. Install nothing yourself.

1. Read `../research-mode/references/skills-manifest.yaml`. For each external, say whether it is in the session's installed skill list, which phase uses it (`used_by`), and where it comes from (`source`). For a missing one, print the install step the source's own page gives; if you do not know it, say `TODO: unknown` and name the source.
2. Check the tool catalog: run `python3 ../research-mode/scripts/tools_catalog.py check <workspace> --all`, and `python3 ../research-mode/scripts/init_workspace.py <workspace> --check` for the figrecipe environment. Each missing row carries its install step from `../research-mode/references/tools.yaml`. Only `active` tools block a playbook step. `doc-coauthoring` is a skill: look for it in the installed skill list.
3. Read `tools/README.md` in the research-space root if it exists: each tool, its entry command, and the playbook that uses it. Check that the entry command is on the PATH (or in `tools/<name>/.venv`). A missing README or an unlisted tool is a finding, not something to guess.
4. List the gaps by phase, most blocking first. A missing external only skips an optional step; say which.

## 4. Confirm

Read both files back and report their paths. Say the model configuration applies to new sessions. Re-running this skill updates both.
