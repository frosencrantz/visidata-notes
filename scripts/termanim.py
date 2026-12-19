"""Render a recorded ANIMATE block (see termscript.py) as an animated SVG.

The animation is sized like the chapter screenshots: the same terminal panel at the
same scale, with a row of sheet tabs above it and a caption and command list below.

- Tabs show VisiData's sheet stack, left to right, with the current sheet highlighted.
  Opening a sheet slides the panel left onto the new sheet; quitting slides back.
- A tab's •N badge is that sheet's selected-row count. When it changes on a sheet
  that isn't current (selecting frequency bins selects rows on the source sheet),
  the tab pulses, so the link between the sheets is visible.
- CSS keyframes only: no script, no external resources. Without animation (reduced
  motion, PDF export, an SVG viewer without CSS animation) the poster frame shows.
"""

import html
import re

TAB_H, BOTTOM_H = 36, 96
SLIDE, OUT, SLIDE_X = 0.4, 0.15, 48
CHIP_FONT, NAME_FONT = 12, 13
BOLD = ' font-weight="bold"'
UI_FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def esc(s):
    return html.escape(s, quote=False)


def short_name(name, limit=22):
    return name if len(name) <= limit else name[:9] + "…" + name[-(limit - 10):]


class Keyframes:
    def __init__(self, total):
        self.T, self.css, self.n = total, [], 0

    def pct(self, t):
        return f"{max(0.0, min(100.0, t / self.T * 100)):.3f}%"

    def anim(self, points, props):
        """points: [(t, {prop: value}, timing)] -> class name."""
        self.n += 1
        name = f"k{self.n}"
        pts = sorted(points, key=lambda p: p[0])
        if pts[0][0] > 0:
            pts.insert(0, (0, pts[0][1], None))
        if pts[-1][0] < self.T:
            pts.append((self.T, pts[-1][1], None))
        body = "".join(
            f"{self.pct(t)}{{{';'.join(f'{k}:{v}' for k, v in vals.items())};"
            f"animation-timing-function:{tm or 'step-end'}}}" for t, vals, tm in pts)
        self.css.append(f"@keyframes {name}{{{body}}}.{name}{{animation:{name} {num(self.T)}s infinite}}")
        return name

    def window(self, t0, t1, fade=0.0):
        if fade:
            return self.anim([(0, {"opacity": 0}, "linear"), (t0, {"opacity": 0}, "linear"),
                              (t0 + fade, {"opacity": 1}, "linear"), (t1 - fade, {"opacity": 1}, "linear"),
                              (t1, {"opacity": 0}, "linear")], props=None)
        return self.anim([(0, {"opacity": 0}, None), (t0, {"opacity": 1}, None), (t1, {"opacity": 0}, None)], None)

    def pulse(self, t0, t1, period=0.5):
        pts, t, hi = [(0, {"opacity": 0}, "linear"), (t0, {"opacity": 0}, "linear")], t0 + 0.15, True
        while t < t1 - 0.3:
            pts.append((t, {"opacity": 1 if hi else 0.3}, "ease-in-out")); hi = not hi; t += period
        pts += [(t1 - 0.3, {"opacity": 1}, "linear"), (t1, {"opacity": 0}, "linear")]
        return self.anim(pts, None)


class Rows:
    """Terminal rows rendered once into <defs> and placed with <use>."""

    def __init__(self, st):
        self.st, self.ids, self.defs = st, {}, []

    def use(self, row, y):
        if row not in self.ids:
            rid = f"r{len(self.ids)}"
            self.ids[row] = rid
            self.defs.append(f'<g id="{rid}">{self.render(row)}</g>')
        return f'<use href="#{self.ids[row]}" y="{num(y)}"/>'

    def render(self, row):
        st = self.st
        cw, ch = st["CELL_W"], st["CELL_H"]
        bgs, texts, x = [], [], 0
        while x < len(row):
            style = row[x][1:]
            start, chars = x, []
            while x < len(row) and row[x][1:] == style:
                chars.append(row[x][0])
                x += 1
            fg, bg, bold, underline, italic = style
            n, px = x - start, st["PAD"] + start * cw
            if bg != st["DEFAULT_BG"]:
                bgs.append(f'<rect x="{num(px)}" y="0" width="{num(n * cw)}" height="{ch}" fill="{bg}"/>')
            text = "".join(chars)
            if not text.strip():
                continue
            text = text.replace(" ", "\u00a0")
            attrs = [f'x="{num(px)}"', f'y="{ch - 4}"', f'textLength="{num(n * cw)}"']
            if fg and fg != st["DEFAULT_FG"]:
                attrs.append(f'fill="{fg}"')
            if bold:
                attrs.append('font-weight="bold"')
            if italic:
                attrs.append('font-style="italic"')
            if underline:
                attrs.append('text-decoration="underline"')
            texts.append(f'<text {" ".join(attrs)}>{esc(text)}</text>')
        return "".join(bgs + texts)


def chips_for(keys):
    out = []
    for k in keys:
        if k == "\r":
            out.append("Enter")
        elif k == " ":
            out.append("Space")
        elif ord(k) < 32:
            out.append("Ctrl+" + chr(ord(k) + 64))
        elif k.isalpha() and k.isupper():
            out += ["Shift", k]
        else:
            out.append(k)
    return out


def render(anim, st):
    """anim: dict(name, alt, frames=[dict(t, screen, sheets)], commands=[dict(t, keys, longname, arg)],
    captions=[(t, text)], total, poster) ; st: termscript's rendering constants."""
    T = anim["total"]
    kf = Keyframes(T)
    rows = Rows(st)
    cols = len(anim["frames"][0]["screen"][0])
    nrows = len(anim["frames"][0]["screen"])
    W = cols * st["CELL_W"] + 2 * st["PAD"]
    panel_h = nrows * st["CELL_H"] + 2 * st["PAD"]
    H = TAB_H + panel_h + BOTTOM_H
    frames = anim["frames"]
    poster = anim["poster"]

    # ---- terminal panel: one group per frame, sliding on sheet changes
    panel = []
    for i, fr in enumerate(frames):
        t0 = fr["t"]
        t1 = frames[i + 1]["t"] if i + 1 < len(frames) else T
        depth = len(fr["sheets"])
        prev_depth = len(frames[i - 1]["sheets"]) if i else depth
        next_depth = len(frames[i + 1]["sheets"]) if i + 1 < len(frames) else depth
        pts = [(0, {"opacity": 0, "transform": "translateX(0px)"}, None)]
        if i and depth != prev_depth:
            dx = SLIDE_X if depth > prev_depth else -SLIDE_X
            # the old screen is gone before the new one fades in, so text never overlaps
            pts += [(t0, {"opacity": 0, "transform": f"translateX({dx}px)"}, None),
                    (t0 + OUT, {"opacity": 0, "transform": f"translateX({dx}px)"}, "ease-out"),
                    (t0 + SLIDE, {"opacity": 1, "transform": "translateX(0px)"}, None)]
        else:
            pts.append((t0, {"opacity": 1, "transform": "translateX(0px)"}, None))
        if i + 1 < len(frames) and next_depth != depth:
            dx = -SLIDE_X if next_depth > depth else SLIDE_X
            pts += [(t1, {"opacity": 1, "transform": "translateX(0px)"}, "ease-in"),
                    (t1 + OUT, {"opacity": 0, "transform": f"translateX({dx}px)"}, None)]
        elif i + 1 < len(frames):
            pts.append((t1, {"opacity": 0, "transform": "translateX(0px)"}, None))
        cls = kf.anim(pts, None)
        uses = "".join(rows.use(r, TAB_H + st["PAD"] + y * st["CELL_H"]) for y, r in enumerate(fr["screen"]))
        base = 1 if i == poster else 0
        panel.append(f'<g class="{cls}" style="opacity:{base}">{uses}</g>')

    # ---- sheet tabs: one group per distinct stack state, pulses on linked changes
    def tabs_svg(sheets, hilite=None):
        parts, x, out = [], 12, []
        items = []
        for k, s in enumerate(sheets):
            label = f"{k + 1} {short_name(s['name'])}"
            badge = f"•{s['selected']}" if s["selected"] else ""
            w = len(label) * 7.0 + (len(badge) * 7.0 + 8 if badge else 0) + 20
            items.append((label, badge, w, k == len(sheets) - 1))
        while len(items) > 1 and sum(i[2] + 6 for i in items) > W - 24:
            items.pop(0)
            if items[0][0] != "…":
                items.insert(0, ("…", "", 26, False))
        for k, (label, badge, w, cur) in enumerate(items):
            fill, stroke, color = ("#2c3a57", "#5b8def", "#dbe6ff") if cur else ("#21262d", "#3d444d", "#9aa3b2")
            out.append(f'<rect x="{num(x)}" y="7" width="{num(w)}" height="24" rx="5" fill="{fill}" '
                       f'stroke="{stroke}" stroke-width="1.5"/>'
                       f'<text x="{num(x + 10)}" y="23.5" font-size="12" fill="{color}"'
                       f'{BOLD if cur else ""}>{esc(label)}</text>')
            if badge:
                bx = x + 10 + len(label) * 7.0 + 8
                out.append(f'<text x="{num(bx)}" y="23.5" font-size="12" font-weight="bold" '
                           f'fill="#e5c07b">{esc(badge)}</text>')
            if hilite is not None and label != "…" and label.startswith(f"{hilite + 1} "):
                parts.append((x, w))
            x += w + 6
        return "".join(out), parts

    tab_groups, pulses = [], []
    states = []
    for i, fr in enumerate(frames):
        key = tuple((s["name"], s["selected"]) for s in fr["sheets"])
        if not states or states[-1][1] != key:
            states.append((i, key))
    for j, (i, key) in enumerate(states):
        t0 = frames[i]["t"]
        t1 = frames[states[j + 1][0]]["t"] if j + 1 < len(states) else T
        sheets = frames[i]["sheets"]
        body, _ = tabs_svg(sheets)
        base = 1 if (i <= poster and (j + 1 == len(states) or states[j + 1][0] > poster)) else 0
        tab_groups.append(f'<g class="{kf.window(t0, t1)}" style="opacity:{base}">{body}</g>')
        if j:
            prev = frames[states[j - 1][0]]["sheets"]
            for k, s in enumerate(sheets[:-1]):
                if k < len(prev) and prev[k]["name"] == s["name"] and prev[k]["selected"] != s["selected"]:
                    _, boxes = tabs_svg(sheets, hilite=k)
                    for bx, bw in boxes:
                        pulses.append(f'<rect class="{kf.pulse(t0, min(t0 + 2.6, T))}" style="opacity:0" '
                                      f'x="{num(bx - 3)}" y="4" width="{num(bw + 6)}" height="30" rx="7" '
                                      f'fill="none" stroke="#4ade78" stroke-width="2.5"/>')

    # ---- captions (bottom left)
    caps = []
    y_cap = TAB_H + panel_h + 26
    for k, (t0, text) in enumerate(anim["captions"]):
        t1 = anim["captions"][k + 1][0] if k + 1 < len(anim["captions"]) else T
        lines = text.split("\n")
        ts = "".join(f'<tspan x="14" dy="{0 if n == 0 else 20}">{esc(l)}</tspan>' for n, l in enumerate(lines))
        visible_at_poster = t0 <= frames[poster]["t"] < t1
        caps.append(f'<text class="{kf.window(t0, t1, fade=0.2)}" style="opacity:{1 if visible_at_poster else 0}" '
                    f'x="14" y="{num(y_cap)}" font-family="{UI_FONT}" font-size="15" fill="#c9d1d9">{ts}</text>')

    # ---- command list (bottom right): past, current, next
    cmds = anim["commands"]
    cx0, cw_, pitch, rh = W - 352, 340, 25, 21
    y_cur = TAB_H + panel_h + 40

    def cmd_row(c, state):
        S = {"past": ("#6b7280", "#363b46", "#6b7280", "✓", "#4ade78", None),
             "current": ("#ffffff", "#8fb4ff", "#ffffff", "▶", "#8fb4ff", "#22314f"),
             "upcoming": ("#a3abb9", "#4a5060", "#a3abb9", "○", "#8b93a3", None)}[state]
        name_c, chip_bd, chip_fg, icon, icon_c, bg = S
        o = []
        if bg:
            o.append(f'<rect x="0" y="0" width="{cw_}" height="{rh}" rx="4" fill="{bg}" stroke="#5b8def" stroke-width="1.2"/>')
        elif state == "upcoming":
            o.append(f'<rect x="0" y="0" width="{cw_}" height="{rh}" rx="4" fill="none" stroke="#3d4350" '
                     f'stroke-width="1" stroke-dasharray="4 3"/>')
        o.append(f'<text x="11" y="15" text-anchor="middle" font-family="{UI_FONT}" font-size="11" '
                 f'font-weight="bold" fill="{icon_c}">{icon}</text>')
        x = 24
        for lab in chips_for(c["keys"]):
            w = max(len(lab) * 7.2 + 10, 18)
            o.append(f'<rect x="{num(x)}" y="3" width="{num(w)}" height="15" rx="3" fill="#1b1f27" '
                     f'stroke="{chip_bd}" stroke-width="1"/><text x="{num(x + w / 2)}" y="14" '
                     f'text-anchor="middle" font-size="{CHIP_FONT - 1}" font-weight="bold" '
                     f'fill="{chip_fg}">{esc(lab)}</text>')
            x += w + 3
        nx = max(x + 8, 110)
        name = c["longname"] or ""
        o.append(f'<text x="{num(nx)}" y="15" font-size="{NAME_FONT}" fill="{name_c}"'
                 f'{BOLD if state == "current" else ""}>{esc(name)}</text>')
        if c["arg"]:
            arg = c["arg"] if len(c["arg"]) <= 18 else c["arg"][:17] + "…"
            o.append(f'<text x="{num(nx + len(name) * 7.8 + 10)}" y="15" font-size="{NAME_FONT - 1}" '
                     f'fill="#6b7280">{esc(arg)}</text>')
        return "".join(o)

    def opacity_at(p):
        return {0: 1, 1: 0.85, -1: 0.85}.get(round(p), 0) if abs(p) <= 1.5 else 0

    times = [c["t"] for c in cmds]
    poster_t = frames[poster]["t"]
    cmd_svg = []
    for i, c in enumerate(cmds):
        def ypos(p):
            return y_cur + p * pitch - rh / 2
        tp = [(0, {"transform": f"translate({num(cx0)}px,{num(ypos(i + 1))}px)",
                   "opacity": opacity_at(i + 1)}, None)]
        for k, tc in enumerate(times):
            pa, pb = i - (k - 1), i - k
            tp += [(tc, {"transform": f"translate({num(cx0)}px,{num(ypos(pa))}px)", "opacity": opacity_at(pa)},
                    "cubic-bezier(.65,0,.35,1)"),
                   (tc + 0.3, {"transform": f"translate({num(cx0)}px,{num(ypos(pb))}px)", "opacity": opacity_at(pb)},
                    None)]
        # where this row sits at the poster frame (for viewers without animation)
        cur_at_poster = max([k for k, tc in enumerate(times) if tc <= poster_t], default=-1)
        p_post = i - cur_at_poster
        base = (f"transform:translate({num(cx0)}px,{num(ypos(p_post))}px);opacity:{opacity_at(p_post)}")
        tn = times[i + 1] if i + 1 < len(times) else T
        state_post = "past" if p_post < 0 else "current" if p_post == 0 else "upcoming"
        variants = ""
        for state, (a, b) in (("upcoming", (0, c["t"])), ("current", (c["t"], tn)), ("past", (tn, T))):
            if b > a:
                variants += (f'<g class="{kf.window(a, b)}" style="opacity:{1 if state == state_post else 0}">'
                             f'{cmd_row(c, state)}</g>')
        cmd_svg.append(f'<g class="{kf.anim(tp, None)}" style="{base}">{variants}</g>')

    # loop seam: quick fade at the end and start
    seam = kf.anim([(0, {"opacity": 0.4}, "linear"), (0.3, {"opacity": 1}, None),
                    (T - 0.3, {"opacity": 1}, "linear"), (T, {"opacity": 0.4}, None)], None)

    css = ("text{white-space:pre}"
           "[class^=k]{transform-box:view-box;transform-origin:0 0}"
           "@media (prefers-reduced-motion: reduce){*{animation:none!important}}" + "".join(kf.css))
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(W)}" height="{num(H)}" '
        f'viewBox="0 0 {num(W)} {num(H)}" role="img" aria-label="{html.escape(anim["alt"])}">',
        f"<title>{esc(anim['alt'])}</title>",
        f"<style>{css}</style>",
        f'<defs><clipPath id="panel"><rect x="0" y="{TAB_H}" width="{num(W)}" height="{num(panel_h)}" rx="6"/>'
        f'</clipPath>{"".join(rows.defs)}</defs>',
        f'<rect width="{num(W)}" height="{num(H)}" rx="8" fill="#161b22"/>',
        f'<g class="{seam}" style="opacity:1">',
        f'<g font-family="{st["FONT"]}">{"".join(tab_groups)}{"".join(pulses)}</g>',
        f'<rect x="0" y="{TAB_H}" width="{num(W)}" height="{num(panel_h)}" rx="6" fill="{st["DEFAULT_BG"]}"/>',
        f'<g clip-path="url(#panel)" font-family="{st["FONT"]}" font-size="{st["FONT_SIZE"]}" '
        f'fill="{st["DEFAULT_FG"]}" lengthAdjust="spacingAndGlyphs" xml:space="preserve">{"".join(panel)}</g>',
        "".join(caps),
        f'<g font-family="{st["FONT"]}">{"".join(cmd_svg)}</g>',
        "</g>",
        "</svg>",
        "",
    ])


def frames_text(anim):
    """Plain-text dump of every distinct frame, for reviewable diffs."""
    out, last = [], None
    for fr in anim["frames"]:
        txt = "\n".join("".join(c[0] for c in r).rstrip() for r in fr["screen"])
        if txt == last:
            continue
        last = txt
        stack = " › ".join(f"{s['name']}{' •%d' % s['selected'] if s['selected'] else ''}" for s in fr["sheets"])
        out.append(f"== t={fr['t']:.2f}s  [{stack}]")
        out.append(txt.rstrip("\n"))
    return "\n".join(out) + "\n"
