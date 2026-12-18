---
name: scientific-slides
description: "Structure and design rules for research slides (lab-report updates and conference/seminar/defense talks): pre-build discovery, 2-line Header (H1 Topic + H2 Focus), mandatory Opening + Body + Closing architecture, journal-style Fig. N captions with A/B/C panel letters, takeaway bands (QUESTION/SUMMARY/KEY POINTS), density limits, Arial/Helvetica typography, footer attribution, and Quarto slides.qmd -> .pptx default workflow. Use with the Presentation playbook. It does not write the slide text and does not generate slide images."
license: MIT
metadata:
  adapted-from: "K-Dense-AI/claude-scientific-writer, skill scientific-slides (MIT, (c) K-Dense Inc.); Gabberflast/academic-pptx-skill; rkdud007/academic-slides"
  changes: "AI image generation and old PowerPoint tooling removed; SKILL.md rewritten for rstack Quarto -> .pptx workflow and academic slide discipline"
---

# Scientific slides

Reference material for the **Presentation** playbook. The playbook owns the steps; this skill is the rulebook for structure, headers, exhibits, density, typography, and footers across every deck. Every title and line of text on a slide is the user's.

## Modes

- **lab-report** (`analysis` or `write` phase): group/lab progress deck built directly from `analysis/` figures via `quarto-slides` (`slides.qmd` -> `.pptx`), with `report-date`, `Subtitle:`/`Focus`, and `Caption:`/`Summary:`/`Key points:` notes. Checked with `number-check` (when numbers are cited) and `check_output.py`; does not require a frozen `report-approved` gate or full `critic`.
- **talk** (`write` phase): conference, seminar, or defense talk. Full structured-argument pipeline (`target.md`, `report-approved`, outline interview + ghost-deck test, `slides.qmd` -> `.pptx` default or optional Beamer, `number-check`, `critic` reader + evidence, `check_output.py`, ending on a **Conclusions** slide for Q&A).

## Pre-build Discovery (3 mandatory questions before drafting)

Before drafting any slide outline, establish with the user:
1. **Audience**: who is in the room, what they already know, and what they need to decide.
2. **One Key Takeaway**: the single sentence the audience should remember if they forget everything else.
3. **Narrative Spine**: choose one structure — **SCR** (Situation–Complication–Resolution), **Funnel + Answer**, or **Answer First**.

## Content Slide Header (fixed 2-line hierarchy above divider rule at `y=1.32 in`)

- **Heading 1 (`##`, `24 pt` Bold `#000000`, single line, `y=0.39 in`)**: **Section / Project / Topic Header** (e.g., `Polydopamine-based Volatile Memristors`, `CV Scan-Rate Kinetics (pH 3.0)`, `Appendix: ...`).
- **Heading 2 (`16 pt` Bold `#1F4E8C`, single line, `y=0.88 in`)**: **Slide Focus / Finding / Subtitle** (e.g., `Bare GCE versus GCE-PDA across scan rates`). Reading the H1 + H2 sequence across the deck must pass the **Ghost-Deck Test** (a complete, coherent argument without body text or notes).

## Mandatory Deck Architecture (Opening + Body + Closing)

1. **Slide 1 (Opening)**: Title slide — `20 pt` Bold `#1F4E8C` uppercase kicker (`y=2.45 in`), `44 pt` Bold `#000000` Deck Title (`38 pt` if > 40 chars, `y=2.90 in`), divider rule (`y=4.45 in`), `20 pt` Regular author/date (`y=4.65 in`), no footer — required in **both** `lab-report` and `talk` modes.
2. **Body**:
   - `talk`: Context/Gap -> dedicated Research Question (slides 2–3) -> Methods (1–2 slides) -> Results (one exhibit/finding per slide) -> Discussion/Limitations.
   - `lab-report`: optional Setup/Question -> Results slides.
3. **Final slide (Closing)**: **Conclusions / Summary & Next Steps** (2–4 concise `16 pt` bullets) — stays on screen during Q&A. Do not end on a bare `"Thank You"`, `"Thanks"`, or `"Questions?"` slide.
4. **Optional post-closing slides (talks only)**: **References** (max 8 per slide) and labeled **Appendix** slides (`Appendix: ...`) placed after Conclusions.

## Exhibit, Figure Caption, and Takeaway Band Rules

1. **Fixed uniform figure zone**: all figure slides use one fixed image zone (`y = 1.52..5.44 in`, `h = 3.92 in`) regardless of whether a takeaway band appears below, so image sizes never jump between slides.
2. **Multi-panel figures (1, 2, or 3 side-by-side)**: NO floating blue headers above images; place **`A`, `B`, `C` (`24 pt` Regular `#000000`) at the top-left corner of each panel**.
3. **Journal-style Figure Caption (BELOW figures, always center-aligned)**: **`Fig. N.` (`14 pt` Bold `#1B2430`) + `(A) ... (B) ...` (`14 pt` Regular `#1B2430`)**, centered (`y = 5.56 in`). Every image slide has `Fig.` / `Scheme` numbering and a descriptive caption/condition line.
4. **Optional Takeaway Band (BELOW caption)**: **`QUESTION` / `SUMMARY` / `KEY POINTS` (`12 pt` Bold `#1F4E8C` UPPERCASE) + `16 pt` Regular `#1B2430` text** (`y = 6.16 in`).
5. **No shadows & clean separators**: zero shadow effects on any shape, picture, or horizontal divider rule; use `" - "` (hyphen/dash) instead of middle dot `·` in kickers, subtitles, and metadata.
6. **One exhibit or comparison per slide**: single centered figure (`figure-full`), 2–3 side-by-side panels (`figure-compare`), or figure left (~58%) + bullets right (~38%, `figure-text`).
7. **Rebuild paper figures for screen legibility**: paper figures usually need larger axis labels and fewer panels for projection; export a fresh figure from `analysis/` rather than editing the image. Read figures in place by relative path (never copy them). Preserve unit casing (`mV/s`, `pH`, `V`).

## Text & Density Discipline (Hard No-Overflow)

1. **Max ~40 words** of body text per slide.
2. **Max 4–5 bullets** per content slide (1–2 lines each, telegraphic phrasing with bold lead-ins).
3. **Split rather than shrink font**: if text or figures do not fit inside the `13.333" x 7.5"` canvas (`0.89"` margins, `11.55"` content width) at the specified type sizes, split into 2 slides. Never shrink font sizes below the floor.
4. **Zero overflow**: no shape, text box, table, or image may extend beyond the slide bounds (verified by `check_output.py`).
5. **Pacing (talks)**: budget at most **1 slide per minute** and aim to finish 1–2 minutes under the slot.

## Typography and 3-Color Palette (`13.333" x 7.500"` canvas, `0.89"` margins)

Default font is **Arial** (cross-platform `.pptx` and `.key`), overridable to **Helvetica** via `font:` YAML front matter in `slides.qmd`.

| Element | Style | Color | Position |
|---|---|---|---|
| Title Slide Kicker | 20 pt Bold UPPERCASE | `#1F4E8C` | `y=2.45 in` |
| Deck Title (Title Slide) | 44 pt Bold (`38 pt` if > 40 chars) | `#000000` | `y=2.90 in` (rule `y=4.45 in`) |
| Title Slide Author / Date | 20 pt Regular | `#1B2430` | `y=4.65 in` |
| Heading 1 (Section / Topic Header) | 24 pt Bold, single line | `#000000` | `y=0.39 in` |
| Heading 2 (Slide Focus / Subtitle) | 16 pt Bold, single line | `#1F4E8C` | `y=0.88 in` (rule `y=1.32 in`) |
| Panel Letters (`A`, `B`, `C`) | 24 pt Regular | `#000000` | Top-left corner of each panel |
| Body text (bullets / paragraphs) | 16 pt Regular | `#1B2430` | Content area |
| Journal Caption (`Fig. N.` + `(A)...`) | 14 pt Bold (`Fig. N.`) + 14 pt Regular | `#1B2430` | Below figures |
| Takeaway Label (`QUESTION`/`SUMMARY`/`KEY POINTS`) | 12 pt Bold UPPERCASE + 16 pt Regular text | `#1F4E8C` / `#1B2430` | Below caption |
| Footer (`Ref: ...`, slide number) | 12 pt Regular | `#6B7280` | Bottom margin |

- **3-color communication-first palette**: `#000000` / `#1B2430` primary dark ink, `#1F4E8C` accent navy, `#6B7280` muted slate on a clean white background. Avoid decorative gradients or extra accent colors.
- **Minimum font floor**: nothing on any slide may fall below `10.5 pt`, and body or caption text must not drop below the table above.

## Footer & Attribution Rules

- **Right corner (`12 pt` `#6B7280`)**: Shows the slide number (`n / total`) on every content slide (all slides except Slide 1 Title slide).
- **Left corner (`12 pt` `#6B7280`)**: ONLY for external citations/references (`Ref: Author (Year), Journal`, from `Ref:` in notes or `ref:` in YAML). If no external reference applies, leave the left footer clean/empty.
- **No internal paths on visible slides**: Do not display internal repo/file paths (`Source: data/raw/...`, `analysis/...`) on any visible slide. Keep internal provenance in YAML front-matter (`source:`) and speaker notes only.

## Default build path & number integrity

- **Quarto `slides.qmd` -> `.pptx`** is the default path using `venue-templates/assets/quarto-slides/` (`quarto render slides.qmd`, then `venue-templates/scripts/check_output.py <slides.pptx>`).
- **Beamer** (`references/beamer_guide.md`, `assets/beamer_template_conference.tex`, `assets/beamer_template_seminar.tex`) is optional when a venue explicitly requires LaTeX PDF. Strip all sample text from templates; never leave or adapt it as content.
- **Number integrity**: every number on a slide is in the report (or verified analysis output) and passes `number-check`. State limits beside the claim they qualify.

## Which file answers what

| Question | Read |
|---|---|
| What order do the slides go in, for this kind of talk? | `references/talk_types_guide.md`, `references/presentation_structure.md` |
| How many slides fit the minutes, and how long per part? | `assets/timing_guidelines.md` |
| How should a figure from the paper change for a slide? | `references/data_visualization_slides.md` |
| Layout, type size, colour, how much on one slide | `references/slide_design_principles.md` |
| What goes wrong most often | `references/common_pitfalls.md` |
| Beamer (optional) | `references/beamer_guide.md`, `assets/beamer_template_conference.tex`, `assets/beamer_template_seminar.tex` |

The timing and layout numbers in the older reference guides are rules of thumb from their authors; the `13.333" x 7.500"` canvas, typography table, density limits, and footer rules above govern all `quarto-slides` decks, and the event's own instructions win if they specify otherwise.

## Sources

- `K-Dense-AI/claude-scientific-writer` (`scientific-slides`, MIT)
- `Gabberflast/academic-pptx-skill` (`https://github.com/Gabberflast/academic-pptx-skill`)
- `rkdud007/academic-slides` (`https://github.com/rkdud007/academic-slides`)
