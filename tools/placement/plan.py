"""A top view of a place for review on a phone: parts as footprints, every service run coloured and styled by its
service, mains labelled, and a trace (place.graph) picked out with the rest faded. Floors are overlaid; the street
(+Z) is at the bottom.

The colours pass a colour-blind separation check on white, and each service also has its own line style (as MEP
drawings do), so no line relies on colour alone.
"""
import math

from PIL import Image, ImageDraw, ImageFont

from .graph import OUT

STYLE = {   # service: colour (the runs kit's Traced hues, stepped for white), dash (px; None = solid), legend name
    "cold": ("#257de0", None, "cold water"), "hot": ("#d7301f", None, "hot water"),
    "vent": ("#00a888", (2, 5), "vent"), "drain": ("#9a5418", None, "drain"),
    "gas": ("#e8730c", (12, 4, 2, 4), "gas"), "steam": ("#c2389a", (10, 5), "steam"),
    "power": ("#008a17", (5, 4), "power"),
}
OTHER = ("#666666", (3, 3), "other")
TEXT, TEXT2, SURFACE, PART, FIXTURE = "#191919", "#666666", "#ffffff", "#d4d4d4", "#ececec"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SS = 2      # drawn at twice the size, then scaled down: smooth lines


def font(px):
    try:
        return ImageFont.truetype(FONT, px * SS)
    except OSError:
        return ImageFont.load_default()


def faded(hexcol, k=0.8):
    c = [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(v + (255 - v) * k):02x}" for v in c)


def dashed(d, pts, fill, width, dash):
    if dash is None:
        d.line(pts, fill=fill, width=width, joint="curve")
        return
    dash = [v * SS for v in dash]
    i, left, on = 0, dash[0], True
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        L, t = math.hypot(x1 - x0, y1 - y0), 0.0
        while t < L:
            step = min(left, L - t)
            if on:
                a, b = t / L, (t + step) / L
                d.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a), (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)],
                       fill=fill, width=width)
            t, left = t + step, left - step
            if left <= 1e-9:
                i, on = (i + 1) % len(dash), not on
                left = dash[i]


def wrap(text, f, width):
    lines = [""]
    for word in text.split():
        trial = (lines[-1] + " " + word).strip()
        if lines[-1] and f.getlength(trial) > width:
            lines.append(word)
        else:
            lines[-1] = trial
    return lines


def draw(place, out, focus=(), max_w=1100, max_h=2300):
    g = place.graph
    hot = set()
    for n in focus:
        hot.update(g.reach(n))
    recs = list(g.recs.values())
    feet = {r.id: [(c[0], c[2]) for c in (place.corners(r)[i] for i in (0, 1, 5, 4))] for r in recs}
    runs = [r for r in place.runs if r["kind"] != "receptor" and r.get("draw") is not False]
    fixtures = [r for r in recs if place.meta(r.part).get("ports")]
    xs = [p[0] for r in fixtures for p in feet[r.id]] + [p[0] for r in runs for p in r["path"]]
    zs = [p[1] for r in fixtures for p in feet[r.id]] + [p[2] for r in runs for p in r["path"]]
    if not xs:      # nothing with services yet: frame every part
        xs, zs = [p[0] for f in feet.values() for p in f], [p[1] for f in feet.values() for p in f]
    x0, z0 = min(xs) - 1.5, min(zs) - 1.5
    s = min(max_w / (max(xs) + 1.5 - x0), max_h / (max(zs) + 1.5 - z0))
    services = [k for k in STYLE if any(r["service"] == k for r in runs)]
    W = max(int((max(xs) + 1.5 - x0) * s), 560)
    sub = place.data["place"].get("plan_note", "street at the bottom") + ", all floors overlaid; rings are risers and drops"
    if focus:
        sub = "tracing " + ", ".join(g.short(n) for n in focus) + " to the outside; " + sub
    sub = wrap(sub, font(14), (W - 24) * SS)
    head = 64 + 20 * len(sub) + 30 * math.ceil(len(services) / 4)
    H = int((max(zs) + 1.5 - z0) * s) + head + 40
    img = Image.new("RGB", (W * SS, H * SS), SURFACE)
    d = ImageDraw.Draw(img)

    def px(x, z):
        return ((x - x0) * s * SS, (head + (z - z0) * s) * SS)

    # parts: structure as outlines, fixtures (parts with ports) filled
    for r in recs:
        m = place.meta(r.part)
        poly = [px(*p) for p in feet[r.id]]
        if m.get("ports"):
            d.polygon(poly, fill=FIXTURE, outline=TEXT if r.id in focus else "#9a9a9a", width=SS * (2 if r.id in focus else 1))
        else:
            d.polygon(poly, outline=PART, width=SS)
    # runs: faded ones first, big pipes under small ones
    def key(r):
        n = g.node(r)
        return (not hot or n in hot, -r["size_in"])
    for r in sorted(runs, key=key):
        col, dash, _ = STYLE.get(r["service"], OTHER)
        n = g.node(r)
        if hot and n not in hot:
            col = faded(col)
        width = round((1.5 + 0.9 * r["size_in"]) * SS)
        pts = [px(p[0], p[2]) for p in r["path"]]
        dashed(d, pts, col, width, dash)
        for a, b in zip(r["path"], r["path"][1:]):   # a riser or a drop: a ring where it passes up or down
            if math.hypot(b[0] - a[0], b[2] - a[2]) < 1e-3 and abs(b[1] - a[1]) > 0.05:
                cx, cy = px(a[0], a[2])
                k = width * 0.9 + 2 * SS
                d.ellipse([cx - k, cy - k, cx + k, cy + k], fill=SURFACE, outline=col, width=max(SS, width // 2))
    # labels: mains, then fixtures, never over one another
    boxes = []

    def label(x, y, text, f, fill, width=None):
        lines = wrap(text, f, width) if width else [text]
        lh = f.getbbox("Ag")[3] + SS
        w, h = max(f.getlength(t) for t in lines), lh * len(lines)
        x = min(max(x, w / 2 + 4 * SS), W * SS - w / 2 - 4 * SS)     # keep it on the image
        y = min(max(y, head * SS + h / 2), (H - 30) * SS - h / 2)
        box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if any(box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1] for b in boxes):
            return
        boxes.append(box)
        for i, t in enumerate(lines):
            d.text((box[0], box[1] + i * lh), t, font=f, fill=fill, stroke_width=2 * SS, stroke_fill=SURFACE)

    small, tiny = font(16), font(13)
    mains = [r for r in runs if r["kind"] == "main" and (not hot or g.node(r) in hot)]
    for r in mains:     # where each service enters or leaves: a dot at the outer end, and its words
        n = g.node(r)
        if n in g.outside:
            end = r["path"][-1] if r["service"] in OUT else r["path"][0]
            cx, cy = px(end[0], end[2])
            k = 6 * SS
            d.ellipse([cx - k, cy - k, cx + k, cy + k], fill=STYLE.get(r["service"], OTHER)[0], outline=SURFACE, width=SS)
            label(cx, cy + 26 * SS, "outside: " + g.outside[n], tiny, TEXT, 200 * SS)
    for r in mains:
        segs = [(math.hypot(b[0] - a[0], b[2] - a[2]), a, b) for a, b in zip(r["path"], r["path"][1:])]
        L, a, b = max(segs, key=lambda t: t[0]) if segs else (0, r["path"][0], r["path"][0])
        label(*px((a[0] + b[0]) / 2, (a[2] + b[2]) / 2), r["id"], small, TEXT)
    for r in fixtures:
        if not hot or r.id in hot or r.id in focus:
            f = feet[r.id]
            label(*px(sum(p[0] for p in f) / 4, sum(p[1] for p in f) / 4), r.row, tiny, TEXT if r.id in focus else TEXT2)
    # title, legend, scale
    d.text((12 * SS, 8 * SS), f"{place.pid}: services from above", font=font(22), fill=TEXT)
    for i, line in enumerate(sub):
        d.text((12 * SS, (38 + 20 * i) * SS), line, font=font(14), fill=TEXT2)
    for i, k in enumerate(services):
        col, dash, name = STYLE[k]
        lx, ly = (12 + (i % 4) * (W - 24) / 4) * SS, (56 + 20 * len(sub) + 30 * (i // 4)) * SS
        dashed(d, [(lx, ly), (lx + 34 * SS, ly)], col, 4 * SS, dash)
        d.text((lx + 42 * SS, ly - 10 * SS), name, font=font(15), fill=TEXT)
    bx, by = 12 * SS, (H - 22) * SS
    d.line([(bx, by), (bx + 5 * s * SS, by)], fill=TEXT, width=2 * SS)
    for i in range(6):
        d.line([(bx + i * s * SS, by - 5 * SS), (bx + i * s * SS, by)], fill=TEXT, width=SS)
    d.text((bx + 5 * s * SS + 8 * SS, by - 10 * SS), "5 m", font=font(14), fill=TEXT2)
    img.resize((W, H), Image.LANCZOS).save(out)
