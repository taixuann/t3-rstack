### Experiment log

Phase: design and analysis (experiments and setup runs happen after design freeze, so logging spans both). Output: `docs/reports/<question>/log.md`, one dated section per session, appended as work happens. Reads `procedure/<slug>.md` or `method/design.md`, the shared `docs/reports/resources.yaml`, and `samples.yaml` (when present). Writes only `log.md` unless the user approves updating the report `README.md` or running `Raw intake`. Raw measurements never go here; they go in `data/raw/` through **Raw intake**.

The log records what was done, as run, against the frozen design or procedure. Never edit the frozen design/procedure; every deviation is a log entry.

1. **Clarify and route (`Inquiry` + `interrogate` + `brainstorming`).** When the user reports what they did on a date, run the **Context pull** (`SKILL.md`; no new note for a routine session), **Inquiry** (`qmd -c <project>`), `interrogate` (interview mode), and `brainstorming` (when troubleshooting) to identify which report(s) (`docs/reports/<question>/`) the session belongs to, which samples (remark patterns in `samples.yaml`) were used, and which steps of `procedure/<slug>.md` or `method/design.md` were run. If one session covered multiple reports, split entries into each report's own `log.md`.
2. **Draft the steps from the files.** When raw files for the session exist, inspect headers via `.raw-viewer/profiles/` (`raw-viewer files inspect`) or run `scripts/log_from_headers.py data/raw/<date>` for supported text exports. It prints a "Steps as run" draft marked "read from file" (acquisition parameters and ranges read from file headers and columns) and leaves what a file cannot tell as `TODO: unknown`. Use it as printed; never add a value a file did not read.
3. **Ask once.** Put every remaining unknown to the user in one short list: operator, sample/channel/junction order, remark tag meanings (`r.[...]` per `samples.yaml`), reagents/solutions with preparation date and age, anything unusual. Record answers as given.
4. **Record the session (`log.md`).** Create `docs/reports/<question>/log.md` from `templates/report/log.md` if missing. Keep the front matter lists of `log.md` (`procedure_ids`, `device_ids`, `instrument_ids`, `raw_folders`) in step with the sessions: add an id the first time a session uses it; each must exist (`check_references.py` fails otherwise). Add one dated section: operator and run ID, units, steps as run, consumables and solutions (batch, prepared on, age at use; reagent age or storage history can explain a result), deviations, observations (`[user]`, cause never asserted), raw-data folder. A log that already is a one-row-per-sample table stays as the index, each row linking to its session; the table never replaces the sessions.
5. **Log deviations.** Record every difference from the frozen `procedure/<slug>.md` or `method/design.md` in one line: what changed, why, and what it may affect.
6. **Check data files for that date.** If raw data files exist for that session/date, ask the user for explicit approval to link them in `log.md` and `docs/reports/<question>/README.md`, and ask whether to run **Raw intake** now to check and standardize filenames/date folders.
7. **Record and close.** Run **Project admin** (Keeping records) when a deviation, new finding, or completed run updates `docs/rstack/decisions.tsv` or `docs/rstack/tasks.md`. When an experiment ends, state which questions it answers and which remain open; the user signs off.

Skills: `interrogate`, `brainstorming`, `show-me-your-work`. Script: `log_from_headers.py` (stdlib; `--selftest`). Specific principles: `principle-raw-data-is-read-only`, `principle-sources-not-memory`.

**Reply:** the report log(s) updated, deviations recorded, data files waiting for approval or **Raw intake**, and unknowns still open.

## Done when

Checked by `scripts/verify_playbook.py` (start it with `start experiment-log question=<slug>`). Items: a bench log with a dated session section and a new `decisions.tsv` row.

- file docs/reports/{question}/log.md
- cmd grep -Eq '^## [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' docs/reports/{question}/log.md
- decision
