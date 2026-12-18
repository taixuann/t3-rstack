#!/usr/bin/env python3
"""Check one custom dashboard view against the built-in rstack dashboard style.

Usage: check_view.py dashboard/views/<name>.html | --selftest
A custom view must work from a static file viewer and match templates/dashboard.html:
title, viewport, color-scheme (light dark), no network or @import, prefers-reduced-motion,
exact light and dark :root tokens with no ad-hoc color tokens, no hardcoded colors in CSS or
inline style="", no gradients/blur/drop shadows, no foreign font-family, and no emoji.
Exit 1 and list what fails.
"""
import re
import sys
from pathlib import Path

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⬆✅❌]")
DASHBOARD_TPL = Path(__file__).resolve().parent.parent / "templates" / "dashboard.html"

COLOR_PROPS = frozenset({
    "color", "background", "background-color", "border", "border-color",
    "border-top", "border-right", "border-bottom", "border-left",
    "border-top-color", "border-right-color", "border-bottom-color", "border-left-color",
    "outline", "outline-color", "fill", "stroke", "text-decoration-color",
    "caret-color", "accent-color", "box-shadow",
})

CSS_NAMED_COLORS = frozenset({
    "aliceblue", "antiquewhite", "aqua", "aquamarine", "azure", "beige", "bisque", "black",
    "blanchedalmond", "blue", "blueviolet", "brown", "burlywood", "cadetblue", "chartreuse",
    "chocolate", "coral", "cornflowerblue", "cornsilk", "crimson", "cyan", "darkblue", "darkcyan",
    "darkgoldenrod", "darkgray", "darkgreen", "darkgrey", "darkkhaki", "darkmagenta",
    "darkolivegreen", "darkorange", "darkorchid", "darkred", "darksalmon", "darkseagreen",
    "darkslateblue", "darkslategray", "darkslategrey", "darkturquoise", "darkviolet", "deeppink",
    "deepskyblue", "dimgray", "dimgrey", "dodgerblue", "firebrick", "floralwhite", "forestgreen",
    "fuchsia", "gainsboro", "ghostwhite", "gold", "goldenrod", "gray", "green", "greenyellow",
    "grey", "honeydew", "hotpink", "indianred", "indigo", "ivory", "khaki", "lavender",
    "lavenderblush", "lawngreen", "lemonchiffon", "lightblue", "lightcoral", "lightcyan",
    "lightgoldenrodyellow", "lightgray", "lightgreen", "lightgrey", "lightpink", "lightsalmon",
    "lightseagreen", "lightskyblue", "lightslategray", "lightslategrey", "lightsteelblue",
    "lightyellow", "lime", "limegreen", "linen", "magenta", "maroon", "mediumaquamarine",
    "mediumblue", "mediumorchid", "mediumpurple", "mediumseagreen", "mediumslateblue",
    "mediumspringgreen", "mediumturquoise", "mediumvioletred", "midnightblue", "mintcream",
    "mistyrose", "moccasin", "navajowhite", "navy", "oldlace", "olive", "olivedrab", "orange",
    "orangered", "orchid", "palegoldenrod", "palegreen", "paleturquoise", "palevioletred",
    "papayawhip", "peachpuff", "peru", "pink", "plum", "powderblue", "purple", "rebeccapurple",
    "red", "rosybrown", "royalblue", "saddlebrown", "salmon", "sandybrown", "seagreen",
    "seashell", "sienna", "silver", "skyblue", "slateblue", "slategray", "slategrey", "snow",
    "springgreen", "steelblue", "tan", "teal", "thistle", "tomato", "turquoise", "violet",
    "wheat", "white", "whitesmoke", "yellow", "yellowgreen",
})

# Selectors that carry the manual theme override; they hold the same tokens as :root.
THEME_ROOTS = {
    f'{root}[data-theme="{mode}"]': mode for root in ("html", ":root") for mode in ("light", "dark")
}
HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")
COLOR_FN_RE = re.compile(r"\b(?:rgba?|hsla?)\s*\(", re.I)
GRADIENT_RE = re.compile(r"\b(?:repeating-)?(?:linear|radial|conic)-gradient\s*\(", re.I)
VAR_SIMPLE_RE = re.compile(r"var\(\s*--[a-zA-Z0-9_-]+\s*\)")
ALLOWED_SHADOW_RE = re.compile(
    r"^(?:none|inherit|initial|unset|var\(--ring\)|0(?:\s+0){2}\s+\d+(?:\.\d+)?(?:px|rem|em)?\s+var\(--[a-z0-9-]+\))$",
    re.I,
)
ALLOWED_FONT_RE = re.compile(r"^(?:var\(--(?:sans|mono)\)|inherit)$", re.I)


def _norm_ws(val: str) -> str:
    val = re.sub(r"\s+", " ", val.strip())
    val = re.sub(r"\(\s+", "(", val)
    return re.sub(r"\s*([),])\s*", r"\1", val)


def _strip_tag_blocks(text: str, tag: str) -> str:
    """Remove all <tag>...</tag> blocks (handling nested tags of the same name)."""
    pat = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
    out, depth, pos = [], 0, 0
    for m in pat.finditer(text):
        closing = bool(m.group(1))
        if not closing:
            if depth == 0:
                out.append(text[pos:m.start()])
            depth += 1
        elif depth > 0:
            depth -= 1
            if depth == 0:
                pos = m.end()
    if depth == 0:
        out.append(text[pos:])
    return "".join(out)


def _strip_non_css(text: str) -> tuple[str, list[str]]:
    """Return (concatenated <style> CSS, list of inline style='' attribute bodies), excluding <script> and <svg>."""
    no_script_svg = _strip_tag_blocks(_strip_tag_blocks(text, "script"), "svg")
    css_parts = re.findall(r"<style\b[^>]*>([\s\S]*?)</style>", no_script_svg, re.I)
    html_only = _strip_tag_blocks(no_script_svg, "style")
    inline_styles = []
    for tag in re.findall(r"<[a-zA-Z][^>]*>", html_only):
        for m in re.finditer(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I):
            body = (m.group(1) or m.group(2) or "").strip()
            if body:
                inline_styles.append(body)
    return "\n".join(css_parts), inline_styles


def _find_matching_brace(text: str, open_idx: int) -> int:
    depth, quote, i, n = 0, "", open_idx, len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _walk_css_blocks(css: str, in_dark: bool = False):
    """Yield (kind, header, body, in_dark) for CSS blocks; kind is 'rule' or 'at-decl'."""
    i, start, quote, n = 0, 0, "", len(css)
    while i < n:
        ch = css[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == ";" and i >= start:
            start = i + 1
            i += 1
            continue
        if ch == "{":
            end = _find_matching_brace(css, i)
            if end < 0:
                break
            header = css[start:i].strip()
            body = css[i + 1:end]
            if header.startswith("@"):
                if re.match(r"^@(?:font-face|page)\b", header, re.I):
                    yield ("at-decl", header, body, in_dark)
                else:
                    dark_here = in_dark or bool(re.search(r"prefers-color-scheme\s*:\s*dark", header, re.I))
                    yield from _walk_css_blocks(body, dark_here)
            else:
                yield ("rule", header, body, in_dark)
            i = end + 1
            start = i
            continue
        i += 1


def _split_decls(block: str) -> list[tuple[str, str]]:
    """Split a CSS declaration block into normalized (property, value) pairs."""
    decls, buf, quote, paren = [], [], "", 0
    i, n = 0, len(block)
    while i < n:
        ch = block[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(block[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            paren += 1
        elif ch == ")" and paren > 0:
            paren -= 1
        elif ch == ";" and paren == 0:
            item = "".join(buf).strip()
            if ":" in item:
                prop, val = item.split(":", 1)
                decls.append((prop.strip().lower(), val.strip()))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if ":" in tail:
        prop, val = tail.split(":", 1)
        decls.append((prop.strip().lower(), val.strip()))
    return decls


def _parse_tokens(css_text: str) -> tuple[dict[str, str], dict[str, str], list[tuple[str, str]]]:
    """Extract (light_root_tokens, dark_root_tokens, non_plot_rule_blocks) from CSS text."""
    clean = re.sub(r"/\*[\s\S]*?\*/", "", css_text)
    light, dark, rules = {}, {}, []
    for kind, header, body, in_dark in _walk_css_blocks(clean):
        theme = THEME_ROOTS.get(header)
        if kind == "rule" and (header == ":root" or theme):
            target = dark if (theme == "dark" or in_dark) else light
            for prop, val in _split_decls(body):
                if prop.startswith("--"):
                    target[prop] = _norm_ws(val)
        elif kind == "rule" and all(re.search(r"\.plot\s+svg\b", s) for s in header.split(",") if s.strip()):
            continue
        else:
            rules.append((header, body))
    return light, dark, rules


def _canonical_tokens() -> tuple[dict[str, str], dict[str, str]]:
    css_text, _ = _strip_non_css(DASHBOARD_TPL.read_text())
    light, dark, _ = _parse_tokens(css_text)
    return light, dark


def _has_meta(text: str, name: str, content: str | None = None) -> bool:
    for tag in re.findall(r"<meta\b[^>]*>", text, re.I):
        nm = re.search(r"""\bname\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.I)
        nval = (nm.group(1) or nm.group(2) or nm.group(3) or "").strip().lower() if nm else ""
        if nval != name:
            continue
        if content is None:
            return True
        cm = re.search(r"""\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.I)
        cval = _norm_ws((cm.group(1) or cm.group(2) or cm.group(3) or "").lower()) if cm else ""
        if cval == content:
            return True
    return False


def _check_decls(decls: list[tuple[str, str]], where: str, errs: list[str]) -> None:
    for prop, val in decls:
        val_clean = _norm_ws(val)
        val_no_vars = VAR_SIMPLE_RE.sub("", val_clean)

        if GRADIENT_RE.search(val_clean):
            errs.append(f"{where}: gradient not allowed ({prop}: {val_clean})")

        if prop in ("backdrop-filter", "-webkit-backdrop-filter") and val_clean.lower() not in ("none", "inherit", "initial", "unset"):
            errs.append(f"{where}: backdrop blur not allowed ({prop}: {val_clean})")
        elif prop in ("filter", "-webkit-filter") and re.search(r"\bblur\s*\(", val_clean, re.I):
            errs.append(f"{where}: blur filter not allowed ({prop}: {val_clean})")

        if prop == "box-shadow" and not ALLOWED_SHADOW_RE.match(val_clean):
            errs.append(f"{where}: drop box-shadow not allowed ({val_clean}); use none, var(--ring), or 0 0 0 <len> var(--...)")

        if prop == "font-family" and not ALLOWED_FONT_RE.match(val_clean):
            errs.append(f"{where}: non-dashboard font-family ({val_clean}); use var(--sans) or var(--mono)")
        elif prop == "font":
            tail = val_clean.split()[-1] if val_clean else ""
            if not ALLOWED_FONT_RE.match(val_clean) and not ALLOWED_FONT_RE.match(tail):
                errs.append(f"{where}: non-dashboard font shorthand ({val_clean}); use var(--sans) or var(--mono)")

        if prop not in ("content", "font-family"):
            if HEX_RE.search(val_no_vars) or COLOR_FN_RE.search(val_no_vars):
                errs.append(f"{where}: hardcoded color ({prop}: {val_clean}); use dashboard var(--...) tokens")
            elif prop in COLOR_PROPS:
                bad_words = [w.lower() for w in re.findall(r"(?<![-\w])[a-zA-Z]+(?![-\w])", val_no_vars) if w.lower() in CSS_NAMED_COLORS]
                if bad_words:
                    errs.append(f"{where}: hardcoded named color {bad_words[0]!r} ({prop}: {val_clean}); use dashboard var(--...) tokens")


def core_problems(text: str) -> list[str]:
    """Core structural checks shared by dashboard.html, provenance.html, and custom views."""
    errs = []
    if not re.search(r"<title>[^<]+</title>", text):
        errs.append("no <title>")
    if not _has_meta(text, "viewport"):
        errs.append('no <meta name="viewport">')
    if not _has_meta(text, "color-scheme", "light dark"):
        errs.append('no <meta name="color-scheme" content="light dark">')
    css_text, _ = _strip_non_css(text)
    if (
        re.search(r"""<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)=["']?(?:https?:)?//""", text, re.I)
        or re.search(r"@import\b", css_text, re.I)
        or re.search(r"""url\(\s*["']?(?:https?:)?//""", css_text, re.I)
    ):
        errs.append("loads something from the network; inline it or copy it beside the view")
    if ":root" not in css_text or "--ink" not in css_text:
        errs.append("no :root tokens (--ink, --bg, ...): copy templates/custom-view.html")
    if "prefers-color-scheme" not in css_text:
        errs.append("no dark-mode variant (prefers-color-scheme)")
    if "prefers-reduced-motion" not in css_text:
        errs.append("no prefers-reduced-motion rule; motion must stop for people who ask")
    m = EMOJI.search(text)
    if m:
        errs.append(f"emoji {m.group()!r}; use a monochrome SVG icon")
    return errs


def _token_problems(light: dict[str, str], dark: dict[str, str], errs: list[str]) -> None:
    canon_light, canon_dark = _canonical_tokens()
    for mode, got, want in (("light :root", light, canon_light), ("dark-mode :root", dark, canon_dark)):
        missing = sorted(k for k in want if k not in got)
        if missing:
            errs.append(f"{mode} missing canonical tokens: {', '.join(missing[:6])}{' ...' if len(missing) > 6 else ''}")
        drifted = sorted(k for k in want if k in got and got[k] != want[k])
        if drifted:
            errs.append(f"{mode} tokens differ from dashboard.html: {', '.join(drifted[:6])}{' ...' if len(drifted) > 6 else ''}")
        adhoc = sorted(k for k, v in got.items() if k not in want and (HEX_RE.search(v) or COLOR_FN_RE.search(v)))
        if adhoc:
            errs.append(f"{mode} defines ad-hoc color tokens: {', '.join(adhoc)}")


def problems(text: str) -> list[str]:
    """Validate one custom dashboard view against templates/dashboard.html style and tokens."""
    errs = core_problems(text)
    css_text, inline_styles = _strip_non_css(text)
    light, dark, rules = _parse_tokens(css_text)
    _token_problems(light, dark, errs)
    for header, body in rules:
        _check_decls(_split_decls(body), header, errs)
    for style_body in inline_styles:
        _check_decls(_split_decls(style_body), 'style="..."', errs)
    return errs


def selftest() -> None:
    tdir = DASHBOARD_TPL.parent
    for name in ("dashboard.html", "provenance.html"):
        text = (tdir / name).read_text()
        assert not core_problems(text), (name, core_problems(text))

    dash = (tdir / "dashboard.html").read_text()
    assert not problems(dash), ("dashboard.html", problems(dash))
    # the manual theme override must carry exactly the :root tokens, or the toggle drifts from the OS theme
    css = re.sub(r"/\*[\s\S]*?\*/", "", _strip_non_css(dash)[0])
    blocks = {h.strip(): dict(_split_decls(b)) for k, h, b, d in _walk_css_blocks(css) if k == "rule"}
    for mode, in_dark in (("light", False), ("dark", True)):
        root = {p: v for k, h, b, d in _walk_css_blocks(css) if k == "rule" and h.strip() == ":root" and d == in_dark for p, v in _split_decls(b) if p.startswith("--")}
        ov = {p: v for p, v in blocks[f'html[data-theme="{mode}"]'].items() if p.startswith("--")}
        assert ov and ov.items() <= root.items(), (mode, sorted(ov.items() - root.items())[:3])

    cv = (tdir / "custom-view.html").read_text()
    assert not problems(cv), ("custom-view.html", problems(cv))
    canon_light, canon_dark = _canonical_tokens()
    cv_light, cv_dark, _ = _parse_tokens(_strip_non_css(cv)[0])
    assert cv_light == canon_light and len(cv_light) == 27, (len(cv_light), len(canon_light))
    assert cv_dark == canon_dark and len(cv_dark) == 25, (len(cv_dark), len(canon_dark))

    # Compliant view with JSON hex strings in <script>, inline nature-single <svg>, and .plot svg rule
    compliant = cv.replace(
        "</style>",
        ".plot svg{background:#fff;font-family:Arial,Helvetica,sans-serif}\n</style>",
    ).replace(
        "</main>",
        '<div class="plot"><svg viewBox="0 0 100 40"><path d="M0 20 L100 10" stroke="#0040FF"/><text font-family="Arial">V</text></svg></div>\n'
        '<script type="application/json" id="data">{"accent":"#10b981","palette":["#0040FF","#E12600"]}</script>\n</main>',
    )
    assert not problems(compliant), ("compliant view failed", problems(compliant))

    # (a) Missing / drifted / ad-hoc :root tokens
    drifted = cv.replace("--bg:#fff;", "--bg:#fafafa;").replace("--brown:#eadfd9;", "--mint:#10b981;")
    got_a = " ".join(problems(drifted))
    assert "differ from dashboard.html" in got_a and "missing canonical tokens" in got_a and "ad-hoc color tokens" in got_a, got_a

    # (b) Ad-hoc bright pill palette / hardcoded colors in CSS and style=""
    bad_colors = cv.replace("</style>", ".pill{background:#10b981;color:white;border-color:teal}\n</style>").replace(
        "<main>", '<main><p style="color:#bbb;background:crimson">x</p>'
    )
    got_b = " ".join(problems(bad_colors))
    assert got_b.count("hardcoded") >= 4, got_b

    # (c) Drop shadow, gradient, blur
    bad_effects = cv.replace(
        "</style>",
        ".hero{background:linear-gradient(135deg,var(--bg),var(--callout));box-shadow:0 8px 24px var(--shade);backdrop-filter:blur(8px);filter:blur(2px)}\n</style>",
    )
    got_c = " ".join(problems(bad_effects))
    for must in ("gradient", "box-shadow", "backdrop blur", "blur filter"):
        assert must in got_c, (must, got_c)

    # (d) Foreign font-family & font shorthand
    for font_css in (
        ".title{font-family:'Instrument Serif',serif}",
        ".body{font-family:Inter,sans-serif}",
        ".h{font-family:'Hanken Grotesk',Roboto,Georgia,sans-serif}",
        ".x{font:15px Inter,sans-serif}",
    ):
        got_d = " ".join(problems(cv.replace("</style>", font_css + "\n</style>")))
        assert "non-dashboard font" in got_d, (font_css, got_d)

    # (e) Missing color-scheme / dark-mode / reduced-motion / viewport / network / emoji
    bare = '<title>x</title><script src="https://cdn.example/x.js"></script><p style="color:#bbb">ok ✅</p>'
    got_e = " ".join(problems(bare))
    for must in ("network", "viewport", "color-scheme", ":root", "dark-mode", "reduced-motion", "hardcoded color", "emoji"):
        assert must in got_e, (must, got_e)

    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    elif len(sys.argv) == 2:
        out = problems(Path(sys.argv[1]).read_text())
        print("\n".join(out) or "view ok")
        sys.exit(1 if out else 0)
    else:
        sys.exit(__doc__)
