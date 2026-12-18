### Paper package

Phase: write (last, immediately after **Paper reconcile**, parallel to **Package results** in `analysis`). Builds `docs/writing/<piece>/submission-crate/` (with `<piece>` venue-agnostic, e.g., `docs/writing/solid-electrolyte-comm/`, `docs/writing/solid-electrolyte-full/`, never prefixed with a journal name): a self-contained **RO-Crate 1.1** bundle holding the final manuscript, `media/sources.lock.yaml`, and an independent, reproducible RO-Crate 1.1 sub-crate (`figures/FigN/`) for every figure. Enforces the 1-to-1 Report-Writing sync invariant: the packaged manuscript and figures must match the frozen `docs/reports/<question>/` evidence state with zero unbacked edits.

Specific principles: `principle-raw-data-is-read-only`, `principle-sources-not-memory`, `principle-prove-it-works`, `principle-academic-ai-integrity`. Skills: `acceptance-checks`, `venue-templates`, `show-me-your-work`. Reads `docs/writing/<piece>/`, `docs/reports/<question>/`, `analysis/`. Writes `docs/writing/<piece>/submission-crate/`, `docs/writing/<piece>/submissions.yaml`, `docs/rstack/decisions.tsv`.

1. **Verify prerequisite gate.** Confirm **Paper reconcile** passed (`sources` `L3` audit, experiment-provenance alignment, `media/sources.lock.yaml`, `number-check`, `check_output.py`, and AI disclosure complete). Stop if any reconcile gate is open.
2. **Build per-figure RO-Crates (`figures/FigN/`).** For every figure in `docs/writing/<piece>/media/figures.yml`, pull its accepted run from `analysis/<name>/package/` (or provenance folder) and run `scripts/build_rocrate.py figure` to produce an independent RO-Crate 1.1 (`ro-crate-metadata.json`, `data/raw/` copied read-only excluding sensitive files via `--exclude-raw`, `scripts/`, `reproduce.py`, and the final figure).
3. **Assemble the submission RO-Crate.** Run `scripts/build_rocrate.py submission` to assemble `docs/writing/<piece>/submission-crate/` with root `ro-crate-metadata.json`, `manuscript/` (final `.pdf`, plus `.docx`/`.tex` if required, `references.bib`, `ai-disclosure.md`), `media/sources.lock.yaml`, and all `figures/FigN/` sub-crates.
4. **Prove reproducibility and integrity.** Run `scripts/build_rocrate.py check docs/writing/<piece>/submission-crate` (validates RO-Crate 1.1 schema and every sha256 hash recursively), and run `reproduce.py` inside a clean copy of each figure crate to verify figures regenerate cleanly.
5. **Record submission state and hand off to Project admin.** Update `docs/writing/<piece>/submissions.yaml` (from `templates/writing/submissions.yaml`) to record the active round's crate path and `status` when packaging or recording a submission round. Log the frozen submission crate in `docs/rstack/decisions.tsv`, close submission-prep tasks in `docs/rstack/tasks.md`, and refresh `docs/reports/<question>/README.md`. Never commit, upload, or publish automatically without explicit user approval.

**Reply:** the `submission-crate/` path, list of packaged `FigN` sub-crates (and any excluded raw inputs), `build_rocrate.py check` result, and `reproduce.py` status.

## Done when

Checked by `scripts/verify_playbook.py` (start it with `start paper-package piece=<piece>`). Items: file (root RO-Crate metadata), cmd (`build_rocrate.py check` exits 0), decision (a new `decisions.tsv` row).

- file docs/writing/{piece}/submission-crate/ro-crate-metadata.json
- cmd python3 {scripts}/build_rocrate.py check docs/writing/{piece}/submission-crate
- decision
