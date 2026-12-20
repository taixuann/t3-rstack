# t3-rstack

T3 Code fork/overlay of [taixuann/rstack](https://github.com/taixuann/rstack) (modeled after [t3-pstack](https://github.com/chhoumann/t3-pstack)). Adds T3-native model orchestration (`~/.config/t3-rstack/models.md`, `delegate_task` role routing via `SessionStart`), project mission-thread coordination (`.rstack/threads.yaml`, `t3_thread_send` / `t3_thread_group`), and upstream sync (`scripts/sync_upstream.sh`).

> Upstream base: [`taixuann/rstack`](https://github.com/taixuann/rstack) (`0.44.0`). Sync updates with `scripts/sync_upstream.sh`.

## rstack

The research counterpart to [pstack](https://github.com/cursor/plugins/tree/main/pstack). pstack helps you write less, higher quality code. rstack helps you run research projects the same way: state the question, pick a playbook, delegate deliberately, and verify every number against a file.

rstack has 22 playbooks, 27 principles and one agent (`critic`, six modes), plus 27 bundled domain skills. You never pick among them by hand: `/rstack:research-mode` reads the project's state and the task, then picks the playbook. For project learning notes use `/rstack:learn-mode`; for cross-project lab wiki protocols use `/rstack:wiki-mode`; for meta workflow governance use `/rstack:playbook-control`.

## The six parts

```mermaid
flowchart TB
  classDef design fill:#dbe7f6,stroke:#4a78b5,color:#14223a,stroke-width:1.5px
  classDef analysis fill:#d9efe0,stroke:#3f9462,color:#12301f,stroke-width:1.5px
  classDef writing fill:#fbeccb,stroke:#b8851f,color:#3a2a08,stroke-width:1.5px
  classDef present fill:#f6dcdc,stroke:#bf5a5a,color:#3a1414,stroke-width:1.5px
  classDef side fill:#ececec,stroke:#8a8a8a,color:#222,stroke-width:1.5px,stroke-dasharray:4 3

  subgraph flow["Every project moves through four parts"]
    direction LR
    D("<b>Design</b><br/>question, hypothesis,<br/>power, protocol"):::design
    A("<b>Analysis</b><br/>plan, run,<br/>review, package"):::analysis
    W("<b>Writing</b><br/>report, draft,<br/>critique, package"):::writing
    P("<b>Presentation</b><br/>lab report, talk"):::present
    D ==> A ==> W ==> P
  end

  M("<b>Admin</b><br/>keeps every part in step<br/>tasks, docs,<br/>state gates"):::side
  S("<b>Support</b><br/>improves every part<br/>figure it out,<br/>correct, reflect"):::side
  flow ~~~ M
  flow ~~~ S

  style flow fill:none,stroke:#8a8a8a,stroke-width:1px
```

| Part | Use it when | Playbooks |
|---|---|---|
| **1. Analysis** | You have data and need figures and claims you can defend | `analysis-plan`, `analysis-run`, `analysis-review`, `analysis-reconcile`, `package-results`, and the `critic` agent. Every figure gets its own provenance folder |
| **2. Experimental design** | You are choosing what to measure, how many, and how to test it | `experimental-design`, with `statistical-power`, `hypotheses` and `what-if-oracle` |
| **3. Project admin** | You need the project to stay organised and in sync | `project-admin` (tasks, docs, exit review, phase briefs; the only writer of `tasks.md`, mirrored to Todoist), plus `init` and `setup-research` |
| **4. Support** | The task matches no playbook, or the method itself needs fixing | `playbook-control` (`figure-it-out`, `correct`, `reflect`, `skill-creator`) |
| **5. Writing** | You have accepted results and are writing a paper, or answering reviewers. You write every paragraph; rstack prepares the report, asks questions and critiques | `paper-preparation`, `paper-writing`, `paper-critique`, `paper-reconcile`, `paper-package`, `reviewer-response`, `peer-review`, and the `critic` agent (reader, evidence, referee, prose). Tools: `quarto`, `pandoc`, `xelatex` |
| **6. Presentation** | You need slides from the same report: a lab update or a conference, seminar or defense talk. You give every title and line of text | `presentation` (modes `lab-report` and `talk`), with `scientific-slides` and `venue-templates` (`quarto-slides`). Tool: `quarto` (`format: pptx`) |

Before the six, rstack also covers the literature loop (`literature-review`, `inquiry`, `report-init`) and raw-data intake (`raw-intake`), project-specific dashboard pages (`custom-view`), config-first builds (`config-first-build`), plus `experiment-log`, `using-rstack` (intent router), `learn-mode` (project understanding) and `wiki-mode` (cross-project lab wiki). The full list is in [docs/references/playbooks.md](docs/references/playbooks.md).

## Principles

Every part follows a small set of principles, stored in `skills/research-mode/principles/`. Some apply everywhere, some to one part only. [docs/guide/06-principles.md](docs/guide/06-principles.md) lists them.

## Install these separately

rstack coaches papers and slides but never writes their prose; it does not view raw files or search the web itself. It calls these tools, which install outside rstack. Without one, only the step that uses it is skipped. `/rstack:setup-research` lists which are missing.

<!-- tools:start -->
| Tool | Group | Status | Used for | Install | Licence |
|---|---|---|---|---|---|
| [`hyperresearch`](https://github.com/jordan-gibbs/hyperresearch) | search | active | Literature search and deep research (Literature review, Inquiry) | `pip install hyperresearch && hyperresearch install` | MIT |
| [`qmd`](https://github.com/tobi/qmd) | search | active | Local search over each project (not data/) and literature-knowledge/ (Inquiry) | `npm install -g @tobilu/qmd` | MIT |
| [`raw-viewer`](https://github.com/taixuann/raw-viewer) | read | active | Inventory and look at data/raw/ (Raw intake) | `see the raw-viewer README` | unknown |
| [`zotero-cli`](https://github.com/54yyyu/zotero-mcp) | read | active | Read and write the Zotero library (papers, annotations) | `uv tool install zotero-mcp-server` | unknown |
| [`figrecipe`](https://github.com/scitex-ai/figrecipe) | plot | active | Figures at journal size with a saved recipe (Analysis plan, Analysis run); the one Python environment for rstack | `uv venv tools/figrecipe/.venv && uv pip install -r pyproject.toml --python tools/figrecipe/.venv/bin/python` | AGPL-3.0-only |
| [`RamanAnalyzer`](https://github.com/mkizilov/RamanAnalyzer) | analyze | candidate | Raman spectra analysis | `git clone https://github.com/mkizilov/RamanAnalyzer tools/RamanAnalyzer` | MIT |
| [`gwyddion`](https://gwyddion.net/) | analyze | candidate | AFM and other SPM images. GUI only: log each operation and its settings in the analysis folder | `brew install gwyddion` | GPL-2.0-or-later |
| [`xps-fitting-workbench`](https://github.com/angzeli/xps-fitting-workbench) | analyze | candidate | XPS peak fitting | `git clone https://github.com/angzeli/xps-fitting-workbench tools/xps-fitting-workbench` | MIT |
| [`pandoc`](https://pandoc.org/) | write | active | Quarto's converter: citations, and reference-doc for journal Word styles | `brew install pandoc` | GPL-2.0-or-later |
| [`quarto`](https://quarto.org/) | write, present | active | Manuscript and slide templates (quarto-paper, quarto-slides) | `brew install --cask quarto` | unknown |
| [`xelatex`](https://www.tug.org/mactex/) | write | active | PDF output from Quarto (quarto-paper uses xelatex) | `brew install --cask mactex-no-gui` | unknown |
| [`frontend-design`](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/frontend-design) | build | active | Layout, type and spacing decisions for a custom view (Custom view) | `/plugin install frontend-design@claude-plugins-official` | unknown |
| [`impeccable`](https://github.com/pbakaus/impeccable) | build | candidate | Optional design critique and polish of a custom view (Custom view). Read its licence before use | `npx impeccable install` | unknown |
| [`pstack`](https://github.com/cursor/plugins/tree/main/pstack) | build | active | Writing and checking code: custom dashboard views and rstack scripts (Custom view, via /pstack:poteto-mode) | `see the pstack README` | MIT |
<!-- tools:end -->

Group `build` is for the `custom-view` playbook (project dashboard pages): `pstack` writes and checks the code, `frontend-design` and `impeccable` guide layout and polish. Install them to build custom views; the dashboard itself needs none of them.

Status `active` means a playbook or script calls the tool; `candidate` means an analysis tool kept for a future project. The catalog is `skills/research-mode/references/tools.yaml`; `python3 skills/research-mode/scripts/tools_catalog.py table` regenerates this table and `check <workspace>` lists what is installed. `doc-coauthoring` is a skill (from [anthropics/skills](https://github.com/anthropics/skills)), listed in `skills-manifest.yaml`. Todoist (MCP) mirrors `tasks.md`: add the connector in your host.

`figrecipe` is AGPL-3.0-only (scitex-ai). It is installed from PyPI; rstack contains none of its code. The 16 presets in `skills/figures/presets/` are YAML files added by the maintainer.

The optional domain skills (`neurokit2`, `lab-hardware-cad`, `analytical-method-validation`, `iso-standards-readiness`) are listed with their sources in `skills/research-mode/references/skills-manifest.yaml`.

## Install

One command per host (GitHub: `taixuann/rstack`):

```bash
claude plugin marketplace add taixuann/rstack && claude plugin install rstack@rstack   # Claude Code
```

```bash
codex plugin marketplace add taixuann/rstack && codex plugin add rstack@rstack   # Codex
```

```bash
agy plugin install https://github.com/taixuann/rstack   # Antigravity (converts the Claude Code manifest)
```

```bash
hermes plugins install taixuann/rstack --enable && hermes plugins auto-update on   # Hermes (per bot: hermes -p <bot> ...)
```

Hermes loads the skills as `rstack:<name>`. Claude-only names (`Agent`, `AskUserQuestion`, the Stop hook) map to Hermes tools in [the adapter](skills/research-mode/references/hermes-adapter.md); each entry skill points at it. `hermes plugins update rstack` updates by hand.

Or run `bash scripts/install.sh [claude|codex|antigravity|hermes|all]` from a clone to install or update on every host present (Antigravity: clones into `~/.gemini/config/plugins/rstack`).

Claude Code leaves auto-update off for third-party marketplaces. Turn it on in `/plugin` > Marketplaces > `rstack`, or update once with `claude plugin update rstack@rstack`. In Claude Code on the web, declare rstack in the repo's `.claude/settings.json` (`extraKnownMarketplaces` and `enabledPlugins`); it loads from the second session on.

## Get started

1. Run `/rstack:setup-research` to bootstrap your `research-space/` workspace (if needed) and write your research profile.
2. Start a project with `/rstack:init projects/<name>`.
3. Use `/rstack:research-mode` whenever you do research that needs rigor. Commands take the `rstack:` prefix.

New here? The [guide](docs/guide/README.md) walks through a first task. Stuck? Ask `/rstack:research-help`.

## A project at a glance

A project's `README.md` carries a research state: explore → design → analysis → write → closed. Work must fit the state, and a state changes only at a gate you approve. Every folder, who writes it and whether it is read-only is in [`layout.md`](skills/research-mode/references/layout.md); `check_plugin.py` fails if this tree and `layout.md` disagree.

<!-- tree:start -->
```text
my-project/
├── README.md                    state: line and the task block
├── AGENTS.md                    operating contract
├── CLAUDE.md                    import stub
├── data/
│   ├── raw/                     measurements as received; sealed and immutable
│   └── metadata/                per-device status flags and lab notes
├── docs/
│   ├── inputs/                  your own words, dated; never edited
│   ├── understanding/           your notes: an index and one note per topic
│   ├── figures/                 figures for project documents
│   ├── illustrations/           config-driven multi-style schematics and HTML viewer
│   ├── literature-review/
│   │   ├── papers/<cite>/       one folder per paper: annotations, alignment
│   │   ├── hyperresearch-reports/   deep-research reports: leads, not read papers
│   │   ├── claims.md            one line per claim, with source and page
│   │   └── references.yaml      which Zotero papers matter
│   ├── reports/<question>/      one folder per question
│   │   └── presentation/<piece>/    slides: Quarto to .pptx
│   ├── writing/<piece>/         manuscript and SI: Quarto to .docx and .pdf
│   └── rstack/
│       ├── tasks.md             the task list, mirrored to Todoist
│       ├── decisions.tsv        decision trail
│       ├── reviews/             one exit review per phase
│       ├── d-inquiry/           deep-research briefs
│       └── writing/<piece>/     control files for one piece
├── analysis/
│   ├── lib/                     shared load.py, style.py, figrules.py
│   └── <name>/                  scripts, figures, tables, package/, export/
├── dashboard/                   rstack.html: project dashboard (built by init)
│   └── views/                   custom views, the only code kept in the project
└── .rstack/                     provenance: one folder per figure run
```
<!-- tree:end -->

How an analysis runs: [analysis-runner](docs/guide/analysis-runner.md). The dashboard shows the logs, tasks, decisions, provenance links, a linked report–procedure–log canvas (from front-matter IDs and `resources.yaml`), a full Devices & Making-Conditions table alongside the crossbar view, and a figure viewer with flags. Build it with `python3 skills/research-mode/scripts/rstack_dashboard.py <project>` (writes `dashboard/rstack.html`; add `--serve --open` to view it and save flags to `docs/rstack/flags.yaml`).

## Docs

- [Docs index](docs/README.md) and [Guide](docs/guide/README.md): modes, scripts by phase, and a first task step by step
- [Playbooks](docs/references/playbooks.md) and [the analysis runner](docs/guide/analysis-runner.md)
- [State charts](docs/references/statechart/README.md) of the project states (TLA+ models)

## Maintainers

This repo is the canonical copy. Edit it here, run `scripts/check_plugin.py`, then commit and push. To update an installed copy, run `claude plugin marketplace update rstack` and `claude plugin update rstack@rstack` (add `--scope project` inside a project).

## Credits

- **Principles.** The 27 principles are written by the maintainer, taixuann.
- **Domain skills.** Most of the bundled domain skills are adapted from K-Dense's [scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) and [claude-scientific-writer](https://github.com/K-Dense-AI/claude-scientific-writer) (MIT). Each adapted skill records its `upstream` and license in its own front matter; `LICENSE` lists the rest (zotero-mcp, Anthropic's `skill-creator`, Pele).
- **Other adapted skills.** `academic-humanizer` is from [AIScientists-Dev/academic-humanizer](https://github.com/AIScientists-Dev/academic-humanizer) (MIT), which builds on [blader/humanizer](https://github.com/blader/humanizer) (MIT). `scientific-slides` also draws on [Gabberflast/academic-pptx-skill](https://github.com/Gabberflast/academic-pptx-skill) and [rkdud007/academic-slides](https://github.com/rkdud007/academic-slides). `figures` adapts orx-figures from alphaXiv OpenResearch (MIT). `scientific-illustration` draws landmark-projection and monochrome-QA principles from [JLSteenwyk/iris](https://github.com/JLSteenwyk/iris) (MIT). `what-if-oracle` has upstream [ashrafkahoush-ux/claude-consciousness-skills](https://github.com/ashrafkahoush-ux/claude-consciousness-skills); its front matter declares CC BY-NC-SA 4.0.
- **Workflow and modes.** Adapted from pstack (cursor/plugins, MIT License, (c) 2026 Lauren Tan).
