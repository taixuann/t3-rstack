---
state: explore                  # explore | design | analysis | write | closed (independent per report)
updated: YYYY-MM-DD
---

# <question, as a sentence>

The index of this question. Everything that answers it is linked from here; the work is in the files next to it. Created by **Report init**; the user names the folder.

**Status:** planned / designed / running / analysed / written. **State:** explore (set in front matter: `explore | design | analysis | write | closed`).

## Objective

TODO: one or two sentences, the user's own words: what this report sets out to achieve. Test structure, if any, on the next line.

## Intention

TODO: the question, the decision it supports, and what counts as success, in the user's words. Unedited quotes carry `[user]`; anything unknown stays `TODO: unknown`.

## Hypotheses

| id | hypothesis | what would refute it | status (candidate / frozen / supported / rejected) |
|---|---|---|---|
| H1 | TODO | TODO | candidate |

## Plan

What must be shown to answer the question, and what proof would count: TODO. Methods and feasibility: TODO (link to `procedure/` once designed). Wiki pages used: TODO.

## Contents

| file | holds | written by |
|---|---|---|
| `procedure/<slug>.md` (or [method/design.md](method/design.md) for a hardware or software setup), `samples.yaml`; the lab inventory is the shared `../resources.yaml`; background reading lives in `docs/understanding/` | the procedure, including the list of analyses to build | Experimental design |
| [log.md](log.md) | what was done as run | Experiment log |
| [results/README.md](results/README.md) | an index of results that answer the question; only when needed | Analysis reconcile |
| claims.yaml, methods.yaml, figures.yaml, citations.yaml, limitations.md | what a paper may say | Paper preparation |

## Analyses, papers and talks

| kind | name | link |
|---|---|---|
| analysis | TODO (status: planned / run / accepted) | `analysis/<name>/` |
| paper or talk | TODO | `docs/writing/<piece>/` or `presentation/<piece>/` in this report |
