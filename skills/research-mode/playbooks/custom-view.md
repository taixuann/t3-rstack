### Custom view

Phase: any. Output: one self-contained page in `dashboard/views/<view>.html`, listed under **Custom views** in the project dashboard. Use it when the project needs a way of looking at its data that the built-in views (`Overview`, `Ideas`, `Writing`, `Reports`, `Lab -> Devices & Conditions / Resources / Raw Data`, `Provenance -> Analyses / Runs / Decisions / All Figures`, 3-tab right panel [`Plot`, `Tasks`, `Needs You`], and `Settings` popover) do not give: a spectrum browser, a map of a wafer, a lab-specific log. The **Devices & Conditions** view (All Samples Matrix / Batch x Condition Matrix, crossbar map, junction status, condition-group and per-file curation saved to `data/metadata/<device>.yaml`, and overlay plots) is built in. Do not rebuild it.

Where code lives: everything reusable lives in rstack (`scripts/`, `templates/`), so a fix there reaches every project. The project keeps only custom views and the small script that builds each one (`dashboard/views/<view>.py`). A view that turns out useful in a second project is a candidate for a built-in view: run `playbook-control` to move it.

Specific principles: `principle-question-first`, `principle-subtract-before-you-add`, `principle-raw-data-is-read-only`, `principle-prove-it-works`. Skills: `poteto-mode` (pstack, writes and checks the code), `frontend-design` (layout, type, spacing), `impeccable` (optional design critique), `figures` (the `nature-single` preset for plots), `interrogate` (interview mode).

Install the three design tools once with `/rstack:setup-research`; it lists what is missing and how to get it. Without them the playbook still works. Follow `references/dashboard-style.md`.

| File | Holds |
|---|---|
| `dashboard/views/<view>.html` | The page. Start from `templates/custom-view.html` |
| `dashboard/views/<view>.py` | Optional builder: reads project files, fills the page, writes the HTML. Read only on `data/raw/` |
| `dashboard/views/<view>/` | Optional assets the page loads (images, data JSON), relative paths only |

1. **Frame the view.** Run `interrogate` (interview mode), a few short rounds: which question does the view answer, which decision does it support, who reads it, which files hold the data. Write the answers in one paragraph. If a built-in view already answers the question, stop and point to it.
2. **Check what exists.** List `dashboard/views/` and the dashboard sidebar. Extend a view before adding one.
3. **Choose the data path.** Embed the data in the page at build time (a JSON blob in a `<script>`). The page must not fetch anything. Name every column, unit and axis by what it means, using the instrument's real names from the file header or `docs/reports/`; if a name is unknown, write `TODO: unknown` and ask.
4. **Design before code.** With `frontend-design`, write a short plan: the one thing the page shows first, the layout in a small ASCII wireframe, the colour that means one thing. Strictly follow the built-in dashboard's flat hairline aesthetic (`references/dashboard-style.md` and `templates/custom-view.html`, mirroring `templates/dashboard.html` / `scripts/rstack_dashboard.py`): `--ink` monochrome single-accent rule, muted status tags, and system `--sans`/`--mono` typography. Never invent ad-hoc bright pill palettes, custom brand accents, gradients, drop shadows, blur, web fonts, or mismatched card styles. Cut anything that does not serve the question.
5. **Build.** Use `poteto-mode` for the code. Copy `templates/custom-view.html`, replace `__TITLE__` and `__BUILT__`, keep every `:root` light/dark token and base component class (`.card`, `.tag`, `.chip`, `.btn`, `.callout`, and tables), and avoid hardcoded CSS or inline colors. Plots follow the `nature-single` preset inside `.plot svg`.
6. **Check.** Run `scripts/check_view.py dashboard/views/<view>.html` (verifies exact token parity with `templates/dashboard.html`, no hardcoded colors/gradients/shadows/foreign fonts, dark mode, reduced motion, no network/emoji), then open the live dashboard (`scripts/rstack_dashboard.py <project> --serve --open`; it re-runs every `dashboard/views/<view>.py` that has a matching `.html` on each page load, so a view script is its own refresh) and open it at 1280 px and 390 px: no console errors, the view appears under Custom views, every number matches its source file. If `impeccable` is installed, run its critique and apply what serves the question.
7. **Record.** Run **Project admin** (Keeping records) to log the decision in `docs/rstack/decisions.tsv` and add a task if the view needs the user's review.

## Done when

Checked by `scripts/verify_playbook.py` (start it with `start custom-view view=<view>`). Items: the page exists, passes the style check, and a new `decisions.tsv` row.

- file dashboard/views/{view}.html
- cmd python3 {scripts}/check_view.py dashboard/views/{view}.html
- decision
