"""Draw the README images (SVG). No project data is used; the flow follows docs/design.md.

    python docs/images/make_figures.py [--out docs/images]

Outputs:
- banner.svg                  title image (own background; same in light and dark)
- pipeline-{light,dark}.svg   how a document becomes a merged PR, and how questions flow back
- social-preview.svg          1280x640 card for the GitHub social preview (convert to PNG to upload)
"""
from __future__ import annotations

import argparse
from pathlib import Path

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

THEMES = {
    "light": {
        "text": "#191919", "muted": "#666666", "surface": "#ffffff", "stroke": "#d0d7de",
        "box": "#f6f8fa", "line": "#8c959f",
        "blue": "#257de0", "blue_fill": "#e8f1fc",
        "orange": "#f47230", "orange_fill": "#fdeee6",
        "aqua": "#00a888", "aqua_fill": "#e3f6f1",
        "purple": "#8250df", "purple_fill": "#f1ebfd",
    },
    "dark": {
        "text": "#efefef", "muted": "#9c9c9c", "surface": "#0d1117", "stroke": "#30363d",
        "box": "#161b22", "line": "#6e7681",
        "blue": "#338ced", "blue_fill": "#132a45",
        "orange": "#e76624", "orange_fill": "#3a2216",
        "aqua": "#00a888", "aqua_fill": "#0f2f29",
        "purple": "#a371f7", "purple_fill": "#2a1f45",
    },
}


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, *, size=14, fill, weight=400, anchor="start", family=None):
    fam = f' font-family="{family}"' if family else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{fam}>{esc(s)}</text>')


def svg(w, h, body, title, desc, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="{FONT}" role="img" aria-labelledby="t d">\n'
            f'<title id="t">{esc(title)}</title><desc id="d">{esc(desc)}</desc>\n'
            + (f"<defs>{defs}</defs>\n" if defs else "")
            + "\n".join(body) + "\n</svg>\n")


# ---------------------------------------------------------------- banner art
def merge_icon(cx, cy, r, disc, ink):
    """GitHub-style merge glyph on a disc."""
    s = r / 30
    x, y = cx - 9 * s, cy
    return [
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{disc}"/>',
        f'<path d="M{x},{y - 13 * s} L{x},{y + 13 * s}" stroke="{ink}" stroke-width="{3 * s}" fill="none"/>',
        f'<path d="M{x},{y - 8 * s} Q{x},{y + 6 * s} {x + 16 * s},{y + 6 * s}" stroke="{ink}" '
        f'stroke-width="{3 * s}" fill="none"/>',
        f'<circle cx="{x}" cy="{y - 13 * s}" r="{4.5 * s}" fill="{disc}" stroke="{ink}" stroke-width="{3 * s}"/>',
        f'<circle cx="{x}" cy="{y + 13 * s}" r="{4.5 * s}" fill="{disc}" stroke="{ink}" stroke-width="{3 * s}"/>',
        f'<circle cx="{x + 19 * s}" cy="{y + 6 * s}" r="{4.5 * s}" fill="{disc}" stroke="{ink}" stroke-width="{3 * s}"/>',
    ]


def art(ox, oy, k):
    """Documents -> four agents -> merged PR, with a question bubble. Origin = left middle."""
    P = lambda x, y: (ox + x * k, oy + y * k)
    out = []
    # dashed flow line
    x0, y0 = P(70, 0)
    x1, _ = P(440, 0)
    out.append(f'<path d="M{x0},{y0} L{x1},{y0}" stroke="#7aa7e0" stroke-opacity="0.6" '
               f'stroke-width="{2.5 * k}" stroke-dasharray="{6 * k} {6 * k}" fill="none"/>')
    # stack of documents
    for i, (dx, dy, op) in enumerate([(-10, -10, 0.45), (-5, -5, 0.7), (0, 0, 1.0)]):
        x, y = P(dx, -38 + dy)
        out.append(f'<rect x="{x}" y="{y}" width="{56 * k}" height="{72 * k}" rx="{6 * k}" '
                   f'fill="#e8eef8" fill-opacity="{op}" stroke="#9fb7da" stroke-width="{1.2 * k}"/>')
    for j in range(5):
        lx, ly = P(9, -24 + j * 11)
        out.append(f'<rect x="{lx}" y="{ly}" width="{(38 if j % 2 == 0 else 28) * k}" height="{3.5 * k}" '
                   f'rx="{1.7 * k}" fill="#7f97bd"/>')
    # agents
    labels = ["normalize", "plan", "implement", "review"]
    for i, lab in enumerate(labels):
        cx, cy = P(125 + i * 85, 0)
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{23 * k}" fill="#257de0" stroke="#9cc8ff" '
                   f'stroke-width="{2 * k}"/>')
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{7 * k}" fill="#ffffff"/>')
        tx, ty = P(125 + i * 85, 48)
        out.append(text(tx, ty, lab, size=round(14 * k), fill="#c9d4ee", anchor="middle"))
    # question bubble over "normalize"
    bx, by = P(108, -84)
    out.append(f'<rect x="{bx}" y="{by}" width="{34 * k}" height="{30 * k}" rx="{8 * k}" fill="#f47230"/>')
    tx1, ty1 = P(119, -54)
    tx2, ty2 = P(125, -28)
    tx3, _ = P(131, -54)
    out.append(f'<path d="M{tx1},{ty1} L{tx2},{ty2} L{tx3},{ty1} Z" fill="#f47230"/>')
    qx, qy = P(125, -62)
    out.append(text(qx, qy, "?", size=round(22 * k), fill="#ffffff", weight=700, anchor="middle"))
    # merged
    mx, my = P(470, 0)
    out += merge_icon(mx, my, 30 * k, "#8957e5", "#ffffff")
    tx, ty = P(470, 52)
    out.append(text(tx, ty, "merged", size=round(14 * k), fill="#c9d4ee", anchor="middle"))
    return out


BG_DEFS = ('<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
           '<stop offset="0" stop-color="#0f1a33"/><stop offset="1" stop-color="#1d2b5a"/></linearGradient>')


def title_block(x, y, k=1.0):
    return [
        text(x, y, "spec-to-merge", size=round(56 * k), fill="#ffffff", weight=700),
        text(x + 2, y + 44 * k, "From raw spec documents to merged pull requests", size=round(23 * k), fill="#c9d4ee"),
        text(x + 2, y + 76 * k, "Agents ask instead of guessing. Every answer becomes part of the spec.",
             size=round(17 * k), fill="#8fa4cc"),
    ]


def badges(x, y, k=1.0):
    out, cx = [], x
    for label, filled in [("Claude Code agents", True), ("GitHub Actions", False), ("Apache-2.0", False)]:
        w = (len(label) * 9.6 + 36) * k
        h = 40 * k
        if filled:
            out.append(f'<rect x="{cx}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="#257de0"/>')
        else:
            out.append(f'<rect x="{cx}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="none" '
                       f'stroke="#5b7fc0" stroke-width="1.5"/>')
        out.append(text(cx + w / 2, y + 26 * k, label, size=round(17 * k), anchor="middle",
                        fill="#ffffff" if filled else "#c9d4ee", weight=600 if filled else 400))
        cx += w + 12 * k
    return out


def banner():
    w, h = 1280, 320
    body = [f'<rect width="{w}" height="{h}" rx="16" fill="url(#bg)"/>']
    body += title_block(64, 112)
    body += badges(66, 222)
    body += art(735, 165, 1.0)
    return svg(w, h, body, "spec-to-merge",
               "Banner: documents flow through four agents (normalize, plan, implement, review) to a merged "
               "pull request; the first agent asks a question.", BG_DEFS)


def social_preview():
    w, h = 1280, 640
    body = [f'<rect width="{w}" height="{h}" fill="url(#bg)"/>']  # square corners: each site crops the card
    body += art(285, 175, 1.45)
    body += title_block(80, 400, 1.0)
    body += badges(82, 520)
    return svg(w, h, body, "spec-to-merge", "Social preview card.", BG_DEFS)


# ---------------------------------------------------------------- pipeline
BW, BH = 200, 66
XS = [60, 300, 540, 780, 1020]


AGENTS = {"spec-normalizer", "issue-planner", "implementer", "reviewer", "closer", "answer-ingest"}


def node(x, y, title, caption, c, kind):
    """kind: you (a person), agent (automatic), auto (GitHub, files, issues: automatic)."""
    mono = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    if kind == "you":
        out = [f'<rect x="{x}" y="{y}" width="{BW}" height="{BH}" rx="10" fill="{c["aqua_fill"]}" '
               f'stroke="{c["aqua"]}" stroke-width="3"/>',
               f'<rect x="{x + 12}" y="{y - 11}" width="46" height="22" rx="11" fill="{c["aqua"]}"/>',
               text(x + 35, y + 5, "YOU", size=12.5, fill="#ffffff", weight=700, anchor="middle")]
    elif kind == "agent":
        out = [f'<rect x="{x}" y="{y}" width="{BW}" height="{BH}" rx="10" fill="{c["blue_fill"]}" '
               f'stroke="{c["blue"]}" stroke-width="1.5"/>']
    else:
        out = [f'<rect x="{x}" y="{y}" width="{BW}" height="{BH}" rx="10" fill="{c["box"]}" '
               f'stroke="{c["stroke"]}" stroke-width="1.5"/>']
    return out + [
        text(x + BW / 2, y + 29, title, size=17, fill=c["text"], weight=700, anchor="middle",
             family=mono if title in AGENTS else None),
        text(x + BW / 2, y + 51, caption, size=13.5, fill=c["muted"], anchor="middle"),
    ]


def right_arrows(y, c, n=4):
    return [f'<path d="M{XS[i] + BW + 4},{y + BH / 2} L{XS[i + 1] - 6},{y + BH / 2}" stroke="{c["line"]}" '
            f'stroke-width="2" fill="none" marker-end="url(#arrow)"/>' for i in range(n)]


def legend(x, y, c):
    items = [("you", c["aqua_fill"], c["aqua"], 3), ("agent, automatic", c["blue_fill"], c["blue"], 1.5),
             ("GitHub / files, automatic", c["box"], c["stroke"], 1.5)]
    out = []
    for label, fill, stroke, sw in items:
        out.append(f'<rect x="{x}" y="{y - 13}" width="22" height="16" rx="4" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="{sw}"/>')
        out.append(text(x + 30, y, label, size=14, fill=c["muted"]))
        x += 30 + len(label) * 7.6 + 26
    return out


def pipeline(theme):
    c = THEMES[theme]
    w, h = 1280, 660
    r1, r2, r3 = 136, 312, 510
    defs = (f'<marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c["line"]}"/></marker>')
    body = [f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="{c["surface"]}" '
            f'stroke="{c["stroke"]}"/>']
    body.append(text(60, 52, "After a one-time setup, you do two things. Everything else runs on its own.", size=21, fill=c["text"],
                     weight=700))
    body += legend(60, 88, c)
    row1 = [("add documents", "commit them to inbox/", "you"), ("spec-normalizer", "normalize, ask", "agent"),
            ("spec/", "normalized spec", "auto"), ("issue-planner", "one issue per unit", "agent"),
            ("issues", "ready when unblocked", "auto")]
    row2 = [("implementer", "tests first, then code", "agent"), ("pull request", "one per issue", "auto"),
            ("reviewer", "against spec + criteria", "agent"), ("auto-merge", "checks + approval (GitHub)", "auto"),
            ("closer", "close, unblock next", "agent")]
    for (t, cap, kind), x in zip(row1, XS):
        body += node(x, r1, t, cap, c, kind)
    for (t, cap, kind), x in zip(row2, XS):
        body += node(x, r2, t, cap, c, kind)
    body += right_arrows(r1, c) + right_arrows(r2, c)
    # issues -> implementer (elbow)
    ix, iy = XS[4] + BW / 2, r1 + BH
    jx = XS[0] + BW / 2
    my = (r1 + BH + r2) / 2 - 6
    body.append(f'<path d="M{ix},{iy + 4} L{ix},{my} L{jx},{my} L{jx},{r2 - 14}" stroke="{c["line"]}" '
                f'stroke-width="2" fill="none" marker-end="url(#arrow)"/>')
    body.append(text((ix + jx) / 2, my - 8, "a ready issue starts the implementer", size=13.5,
                     fill=c["muted"], anchor="middle"))
    # review -> fix loop (below row 2)
    px, rx = XS[1] + BW / 2, XS[2] + BW / 2
    by = r2 + BH
    body.append(f'<path d="M{rx},{by + 4} C{rx},{by + 44} {px},{by + 44} {px},{by + 8}" stroke="{c["line"]}" '
                f'stroke-width="2" fill="none" stroke-dasharray="5 4" marker-end="url(#arrow)"/>')
    body.append(text((px + rx) / 2, by + 52, "changes requested: fix (bounded)", size=13.5, fill=c["muted"],
                     anchor="middle"))
    # questions band
    body.append(f'<path d="M40,{r3 - 58} L{w - 40},{r3 - 58}" stroke="{c["stroke"]}" stroke-width="1"/>')
    body.append(text(60, r3 - 24, "When something is unclear (any agent)", size=19, fill=c["text"], weight=700))
    row3 = [("sort the doubt", "blocker / assumption / nit", "agent"), ("question issue", "only blockers hold work", "auto"),
            ("answer", "a comment on the issue", "you"), ("answer-ingest", "fold the answer in", "agent"),
            ("spec/ updated", "held work resumes", "auto")]
    for (t, cap, kind), x in zip(row3, XS):
        body += node(x, r3, t, cap, c, kind)
    body += right_arrows(r3, c)
    body.append(text(60, h - 28, "Work waits for you only when a loop or budget limit is hit (label "
                     "s2m:needs-human)  ·  paused: true stops everything", size=14, fill=c["muted"]))
    return svg(w, h, body, "spec-to-merge pipeline",
               "After a one-time setup, you do two things: add documents to inbox and answer questions. Everything else is automatic: "
               "documents are normalized into spec, planned into issues, implemented as pull requests, reviewed "
               "with a bounded fix loop, auto-merged and closed. Doubts are classified; blockers become question "
               "issues, and answers are folded into the spec so held work resumes.",
               defs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent))
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "banner.svg").write_text(banner(), encoding="utf-8")
    (out / "social-preview.svg").write_text(social_preview(), encoding="utf-8")
    for t in THEMES:
        (out / f"pipeline-{t}.svg").write_text(pipeline(t), encoding="utf-8")
