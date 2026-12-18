# Output requirements: what a built manuscript, SI, docx and pdf must satisfy

Two style kinds, two templates. **Writing** (manuscript, SI, review): `assets/quarto-paper/`. **Presentation** (talks, report slides): `assets/quarto-slides/`. In both, the look lives in style files and the `.qmd` holds text only. Publisher values come from `specs/`; a value there marked `not specified` is `TODO: unknown` here and is not checked.

`scripts/check_output.py <file> --publisher acs|nature [--widths 9,14]` checks the rows marked **checked**. Run it on every built docx and pdf before a freeze.

## Writing: manuscript and SI

| Requirement | ACS | Nature | Where it is set | Checked |
|---|---|---|---|---|
| Page size | US Letter 8.5 x 11 in (the ACS Word template and the JACS proof) | not specified | reference docx; `papersize` in `_quarto.yml` | yes (ACS) |
| Margins | 1 in = 2.54 cm on all four sides. Never copy an old SI's 1.25 in right margin | not specified | reference docx; `geometry` in `_quarto.yml` | yes (ACS) |
| Font and spacing | Times 12 pt. Double spacing for the manuscript (`TA_Main_Text`), single for the SI | not specified | reference docx styles | no |
| Alignment | Running text Justify, set on the paragraph. Headings, title, authors and the contents list stay left or centred as styled | not specified | `style/postprocess.py` | yes |
| Tables | Full text width, centred. Number cells centred, text cells Justify. Caption above, kept with the table | not specified | `style/postprocess.py` | yes |
| Figure size | Printed width by panels: 9 cm for one panel, 14 cm for two or more in a row. One rule for the whole paper, so panels look alike. Never typed in a qmd | not specified | `width:` in `media/figures.yml` (stored in the PNG, read by `style/labels.lua`) | yes (`--widths`) |
| Panel letters | Upper case, regular, Arial, over the left edge of each panel | lower case, bold | `label:` in `media/figures.yml` | no |
| Figure and table numbers, cross-references | Automatic (`style/labels.lua`). SI prefix "S". Never typed | same | `numbering:` in `_metadata.yml` | no |
| Citations | Superscript, official `american-chemical-society.csl`, manuscript and SI alike; `shortjournal` (CASSI) on each bib entry | `nature.csl` superscript, or `nature-brackets.csl` if the journal asks for [1] | `csl:` in `_metadata.yml` | no |
| SI page numbers | S1, S2, ... in the footer | not specified | reference docx footer | no |
| Figure sources | Prefer SVG (analysis `.svg` + `.pdf`); an SVG panel stays vector in the PDF, Word gets the 600 dpi PNG twin. Every panel names its source; sha256 in `media/sources.lock.yaml`; a changed source blocks a freeze | same | `style/compose_panels.py`, `freeze.py` (in the project `scripts` folder) | yes (`--check`) |

## Outputs

| Output | Requirement |
|---|---|
| pdf | Default primary manuscript output, built with Quarto (`quarto-paper` -> xelatex) from `.qmd`. Must match the publisher's page size, margins, and figure widths (`check_output.py`). |
| docx | Generated alongside `.pdf` when collaborating with supervisors/co-authors or when the journal requires Word submission. Open it in Word to check: pandoc and python-docx cannot show layout |
| tex | Optional source export when a venue mandates LaTeX source submission |
| pptx | Default primary presentation output (`quarto-slides` -> `postprocess.py`, `check_output.py`). See below |

## Presentation

Canvas: **16:9 widescreen, 13.333 in x 7.500 in** with **0.89 in** margins (`11.55 in` content width, matching PowerPoint and Keynote). Style lives in `assets/quarto-slides/postprocess.py`; content lives in `slides.qmd`.

### Typography and colors

Default font is **Arial** (cross-platform `.pptx` + `.key`), overridable via `font:` YAML front-matter in `slides.qmd` (`Arial` or `Helvetica`). Minimum font size floor is **10.5 pt** anywhere; body and caption text must not drop below spec (split slides rather than shrinking font).

| Element | Size & Weight | Color | Position / Where set |
|---|---|---|---|
| Title Slide Kicker | 20 pt Bold UPPERCASE | `#1F4E8C` | `y=2.45 in`, `postprocess.py` |
| Deck Title (Title Slide) | 44 pt Bold (`38 pt` if > 40 chars) | `#000000` | `y=2.90 in` (rule `y=4.45 in`), `postprocess.py` |
| Title Slide Author / Date | 20 pt Regular | `#1B2430` | `y=4.65 in`, `postprocess.py` |
| Heading 1 (Section / Topic Header) | 24 pt Bold, single line | `#000000` | `y=0.39 in`, `postprocess.py` |
| Heading 2 (Slide Focus / Subtitle) | 16 pt Bold, single line | `#1F4E8C` | `y=0.88 in` (rule `y=1.32 in`), `postprocess.py` |
| Panel Letters (`A`, `B`, `C`) | 24 pt Regular | `#000000` | Top-left corner of each panel, `postprocess.py` |
| Body text (bullets / paragraphs) | 16 pt Regular | `#1B2430` | Content area, `postprocess.py` |
| Journal Caption (`Fig. N.` + `(A)...`) | 14 pt Bold (`Fig. N.`) + 14 pt Regular | `#1B2430` | Below figures, `postprocess.py` |
| Takeaway Label (`QUESTION` / `SUMMARY` / `KEY POINTS`) | 12 pt Bold UPPERCASE + 16 pt Regular text | `#1F4E8C` / `#1B2430` | Below caption, `postprocess.py` |
| Footer (`Ref: ...`, slide number) | 12 pt Regular | `#6B7280` | Bottom margin, `postprocess.py` |

### Archetypes and content rules

`postprocess.py` auto-detects 5 layout archetypes from standard Quarto `slides.qmd`:

| Archetype | Trigger / Structure |
|---|---|
| `title` | Slide 1 if title/subtitle/author/date with no images, or `layout: title` |
| `figure-compare` | 2–3 images side-by-side + `A`/`B`/`C` top-left panel letters + journal-style `Fig. N.` caption below + optional `QUESTION`/`SUMMARY`/`KEY POINTS` band + footer |
| `figure-full` | 1 image centered + journal-style `Fig. N.` caption below + optional takeaway band + footer |
| `figure-text` | 1 image left (~58%) + bullets/text right (~38%) + journal-style `Fig. N.` caption + footer |
| `text-only` | `16 pt` bullets/paragraphs/table + footer |

| Requirement | Rule | Where it is set |
|---|---|---|
| Opening & Closing | Slide 1 must be a Title slide (no footer); final slide must be Summary / Conclusions & Next Steps (never a bare `"Thank You"` / `"Questions?"` slide) | `slides.qmd`, `check_output.py` |
| Headers (H1 & H2) | Fixed 2-line header above divider rule (`y=1.32 in`): single-line H1 (`24 pt` Bold `#000000`) Section/Topic + single-line H2 (`16 pt` Bold `#1F4E8C`) Slide Focus/Subtitle | `slides.qmd`, `postprocess.py` |
| Figures & Captions | Read in place from `analysis/` by relative path, never copied. Fixed uniform figure zone across all figure slides (`y = 1.52..5.44 in`, `h = 3.92 in`) so image sizes never jump between slides. NO floating blue banners above images; use `A`/`B`/`C` (`24 pt`) top-left panel letters and center-aligned (`PP_ALIGN.CENTER`) journal-style `Fig. N.` / `Scheme N.` (`14 pt`) caption below figures | `slides.qmd`, `postprocess.py`, `check_output.py` |
| Shapes, Shadows & Separators | Zero shadow effects on any shape, picture, or horizontal divider rule (`effectRef idx="0"`, empty `effectLst`). Use `" - "` (hyphen/dash) instead of middle dot `·` in kickers, subtitles, and metadata | `slides.qmd`, `postprocess.py`, `check_output.py` |
| Footers & Attribution | Right footer (`12 pt`): slide number (`n / total`) on every content slide. Left footer (`12 pt`): `Ref:` citations only when present; do not render internal `Source: data/...`, `data/raw/`, or `analysis/` paths on visible slides (keep in YAML `source:` and speaker notes) | `postprocess.py`, `check_output.py` |
| Units | Figure labels and captions preserve unit casing (`mV/s`, `pH`, `V`). Never `.upper()` a label | `postprocess.py` |
| Check | Run `scripts/check_output.py <slides.pptx>` (checks 16:9 `13.33 x 7.5 in ± 0.05 in`, `Arial`/`Helvetica` font family, `>= 10.5 pt` floor, non-empty title & `12 pt` right-footer slide number on content slides, `Fig.`/`Scheme` on image slides, centered figure captions, zero shadow effects, no `·` separators, Opening + Closing structure, no internal paths on visible slides, and no shape overflow). Open in PowerPoint or Keynote to visually inspect | `scripts/check_output.py` |
