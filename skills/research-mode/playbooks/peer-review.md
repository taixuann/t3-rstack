### Peer review

Review someone else's manuscript, proposal, or analysis. Specific principles: `principle-academic-ai-integrity`, `principle-sources-not-memory`. Skills: `peer-review`, `audit` (optional cross-vendor second opinion, only when confidentiality permits).

1. **Confidentiality gate.** Per COPE, Elsevier, and Nature policies, Do not upload confidential manuscripts, supplementary files, or unpublished data under peer review into public generative AI tools without explicit authorization. The human reviewer bears full accountability for every sentence of the review and must disclose any permitted language polishing if required by the journal.
2. Read the whole artifact before judging. Note the claims and the evidence offered for each.
3. Use the `peer-review` skill. Check methods against claims, statistics against design, figures against numbers.
4. Report BLOCKING issues separately from observations and suggestions, with a calibrated recommendation.
5. Do not rewrite the work; point to the location and the fix needed.
6. **Hand off to Project admin.** Run **Project admin** (Keeping records) to log the review outcome in `docs/rstack/decisions.tsv` and update `docs/rstack/tasks.md` if follow-up tasks changed.

**Reply:** summary of the work, blocking issues, other concerns, and recommendation.

## Done when

Checked by `scripts/verify_playbook.py` (start it with `start peer-review`). Items: a new `decisions.tsv` row.

- decision
