#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools[woff]", "uharfbuzz"]
# ///
"""Draws the artwork in this folder.

To add a tool, add a line to STACK, then run:  uv run assets/build.py
That also updates the picture's description in the README.
Each entry is "Label": "icon", where icon is a simpleicons.org slug, a URL to a
one-color SVG, or "=XX" to print the letters XX instead of a logo.
"""

import hashlib
import io
import math
import re
import tempfile
import urllib.request
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

DEVICON = "https://cdn.jsdelivr.net/gh/devicons/devicon@v2.17.0/icons/"
LOBE = "https://cdn.jsdelivr.net/npm/@lobehub/icons-static-svg@1.107.0/icons/"
ORCA = "https://cdn.jsdelivr.net/gh/stablyai/orca@b093a5ab9672d3ff275d9d666a70b0f29ab41671/resources/logo.svg"

# One lane per group, in the order the lanes leave the trunk. Each needs a shade in COLORS.
STACK = {
    "Languages": {
        "TypeScript": "typescript",
        "JavaScript": "javascript",
        "Python": "python",
        "C#": DEVICON + "csharp/csharp-plain.svg",
        "SQL": "=SQL",
        "Go": "go",
        "Bash": "gnubash",
        "HTML": "html5",
        "CSS": "css",
        "Sass": "sass",
        "GraphQL": "graphql",
        "Liquid": "shopify",
        "HCL": "=HCL",
        "C": "c",
    },
    "AI": {
        "Claude": "claude",
        "Claude Code": "claudecode",
        "OpenAI": LOBE + "openai.svg",
        "Codex": LOBE + "codex.svg",
        "Grok": LOBE + "grok.svg",
        "Cursor": "cursor",
        "VS Code": DEVICON + "vscode/vscode-plain.svg",
        "Orca": ORCA,
        "OpenCode": "opencode",
        "Gemini": "googlegemini",
        "Ollama": "ollama",
        "MCP": "modelcontextprotocol",
        "AI SDK": "vercel",
    },
    "Frontend": {
        "React": "react",
        "Next.js": "nextdotjs",
        "React Native": "react",
        "Expo": "expo",
        "Vue": "vuedotjs",
        "Hydrogen": "shopify",
        "TanStack": "tanstack",
        "Tailwind CSS": "tailwindcss",
        "shadcn/ui": "shadcnui",
        "Base UI": "baseui",
        "DaisyUI": "daisyui",
        "Motion": "https://cdn.jsdelivr.net/gh/pheralb/svgl@main/static/library/motion.svg",
        "Bootstrap": "bootstrap",
        "WXT": "wxt",
    },
    "Backend": {
        "Node.js": "nodedotjs",
        "NestJS": "nestjs",
        "Express": "express",
        ".NET": "dotnet",
        "FastAPI": "fastapi",
        "Payload CMS": "payloadcms",
        "Better Auth": "betterauth",
        "Zod": "zod",
        "Stripe": "stripe",
    },
    "Infrastructure": {
        "Docker": "docker",
        "Terraform": "terraform",
        "Cloudflare": "cloudflare",
        "AWS": DEVICON + "amazonwebservices/amazonwebservices-plain-wordmark.svg",
        "Vercel": "vercel",
        "GitHub Actions": "githubactions",
        "GitLab CI": "gitlab",
        "Proxmox": "proxmox",
        "Coolify": "coolify",
        "Dokploy": "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/dokploy.svg",
    },
    "Tools and tests": {
        "Vite": "vite",
        "Bun": "bun",
        "pnpm": "pnpm",
        "uv": "uv",
        "Biome": "biome",
        "Vitest": "vitest",
        "Jest": "jest",
        "Testing Library": "testinglibrary",
        "Playwright": DEVICON + "playwright/playwright-plain.svg",
        "Selenium": "selenium",
        "pytest": "pytest",
        "xUnit": "=xU",
    },
    "Data": {
        "PostgreSQL": "postgresql",
        "Supabase": "supabase",
        "SQLite": "sqlite",
        "SQL Server": DEVICON + "microsoftsqlserver/microsoftsqlserver-plain.svg",
        "Redis": "redis",
        "Dexie": "=Dx",
        "Drizzle": "drizzle",
        "TypeORM": "typeorm",
    },
}

HELLO = "Hey there, I’m Chris."
ABOUT = "Full stack engineer building self-hosted, privacy-focused, open-source tools."

# One shade per lane. The first is the outer edge of every letter, and the first lane.
# "icon" is for the small project icons, in shades that work on dark and light alike.
COLORS = {
    "dark": ["#e6ecf2", "#cdd4db", "#b4bcc6", "#9ba5b1", "#848f9c", "#6d7a88", "#576574"],
    "light": ["#1f2730", "#2f3841", "#3f4853", "#4f5a65", "#616c78", "#747f8b", "#86929f"],
    "icon": ["#667381", "#84919f", "#a2b0be"],
}
# The commit on each i, and the one that runs down the branches.
DOT = {"dark": "#e2ac2b", "light": "#cf9417", "icon": "#d99f22"}
THEMES = {
    "dark": {"page": "#0d1117", "ink": "#f0f6fc", "soft": "#9ea7b3"},
    "light": {"page": "#ffffff", "ink": "#1f2328", "soft": "#59636e"},
    "icon": {"page": "none"},
}
EASE = (0.55, 0.0, 0.25, 1.0)
HERE = Path(__file__).parent


# ---------------------------------------------------------------- files from the web


def fetch(url: str) -> bytes:
    cache = Path(tempfile.gettempdir()) / "readme-art" / hashlib.sha1(url.encode()).hexdigest()
    if not cache.exists():
        cache.parent.mkdir(exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "readme-art"})
        cache.write_bytes(urllib.request.urlopen(req, timeout=30).read())
    return cache.read_bytes()


# ---------------------------------------------------------------- lettering


class Line:
    """A line made of straights and arcs. Headings: 0 east, 90 south, 180 west, 270 north."""

    def __init__(self, x, y, heading, parts=()):
        self.start, self.heading, self.parts = (x, y), heading, list(parts)

    def go(self, length):
        self.parts.append((length, 0, 0))
        return self

    def turn(self, degrees, radius):  # positive turns left
        self.parts.append((0, degrees, radius))
        return self

    def lane(self, d):
        """The same line, shifted d to the traveller's left."""
        h = math.radians(self.heading)
        x, y = self.start[0] + math.sin(h) * d, self.start[1] - math.cos(h) * d
        return Line(x, y, self.heading, [(n, a, r - math.copysign(1, a) * d if a else 0) for n, a, r in self.parts])

    def walk(self):
        """Yields (length so far, x, y, svg command) after each piece."""
        (x, y), h, run = self.start, math.radians(self.heading), 0.0
        yield 0.0, x, y, f"M{x:.2f} {y:.2f}"
        for length, angle, r in self.parts:
            if not angle:
                x, y, run = x + math.cos(h) * length, y + math.sin(h) * length, run + length
                yield run, x, y, f"L{x:.2f} {y:.2f}"
                continue
            side, steps = math.copysign(1, angle), math.ceil(abs(angle) / 170)
            for _ in range(steps):
                step = math.radians(abs(angle) / steps)
                cx, cy = x + math.sin(h) * r * side, y - math.cos(h) * r * side
                h -= side * step
                x, y, run = cx - math.sin(h) * r * side, cy + math.cos(h) * r * side, run + r * step
                yield run, x, y, f"A{r:.2f} {r:.2f} 0 0 {int(side < 0)} {x:.2f} {y:.2f}"

    @property
    def d(self):
        return "".join(p[3] for p in self.walk())

    @property
    def length(self):
        return list(self.walk())[-1][0]


def letter(ch, x, base, w, tall):
    """Returns ([(line, outer side)], width). The outer side carries the first lane color."""
    r = w / 2
    if ch in "og":
        bowl = tall / 2 - r
        ring = (Line(x + 2 * bowl + r, base - tall / 2, 270).turn(360, bowl), -1)
        return [ring], 2 * bowl + w
    if ch == "i":
        return [(Line(x + r, base - tall, 90).go(tall), -1)], w
    if ch == "t":
        up, foot, left = tall * 0.35, tall * 0.23, tall * 0.17
        stem = Line(x + left + r, base - tall - up, 90).go(tall + up - r - foot).turn(90, foot).go(tall * 0.09)
        bar = Line(x, base - tall + r, 0).go(left + w + tall * 0.21)
        return [(bar, 1), (stem, -1)], left + w + tall * 0.21
    arch = tall * (0.346 if ch == "n" else 0.284)
    leg = tall - r - arch
    hump = lambda x: (Line(x + r, base, 270).go(leg).turn(-180, arch).go(leg), 1)
    if ch == "n":
        return [hump(x)], 2 * arch + w
    behind = (Line(x + r + 2 * arch, base - leg, 270).turn(-180, arch).go(leg), 1)
    return [behind, hump(x)], 4 * arch + w


# ---------------------------------------------------------------- drawing


class Art:
    def __init__(self, width, theme, moving=True):
        self.width, self.t, self.moving = width, THEMES[theme], moving
        self.lanes, self.dot = COLORS[theme], DOT[theme]
        self.body, self.defs, self.fonts = [], {}, {}

    def add(self, s):
        self.body.append(s)

    def cue(self, cls, start, took=None):
        """Animation class and timing, or nothing for still art."""
        if not self.moving:
            return ""
        return f' class="{cls}" style="--w:{start:.2f}s{f";--t:{took:.2f}s" if took else ""}"'

    # text is drawn as outlines, so it looks the same on every machine
    def shape(self, text, weight, size):
        if weight not in self.fonts:
            url = f"https://cdn.jsdelivr.net/npm/@fontsource/mona-sans@5.2.6/files/mona-sans-latin-{weight}-normal.woff2"
            tt = TTFont(io.BytesIO(fetch(url)))
            tt.flavor, plain = None, io.BytesIO()
            tt.save(plain)
            self.fonts[weight] = (tt, hb.Font(hb.Face(plain.getvalue())))
        tt, font = self.fonts[weight]
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        k, x, out = size / tt["head"].unitsPerEm, 0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            key = f"t{weight}-{info.codepoint}"
            if key not in self.defs:
                pen = SVGPathPen(tt.getGlyphSet(), lambda v: f"{v:.0f}")
                tt.getGlyphSet()[tt.getGlyphName(info.codepoint)].draw(TransformPen(pen, (1, 0, 0, -1, 0, 0)))
                self.defs[key] = pen.getCommands()
            if self.defs[key]:
                out.append(f'<use href="#{key}"' + (f' x="{x}"' if x else "") + "/>")
            x += pos.x_advance
        return "".join(out), x * k, k

    def text(self, x, y, text, size, weight=500, color="ink", middle=False, start=0.0):
        glyphs, width, k = self.shape(text, weight, size)
        x -= width / 2 if middle else 0
        self.add(f'<g fill="{self.t[color]}"{self.cue("f", start)}><g transform="translate({x:.1f} {y:.1f}) scale({k:.4f})">{glyphs}</g></g>')

    def logo(self, icon):
        key = "i" + hashlib.sha1(icon.encode()).hexdigest()[:6]
        if key not in self.defs:
            url = icon if "/" in icon else f"https://cdn.jsdelivr.net/npm/simple-icons@16.41.0/icons/{icon}.svg"
            svg = fetch(url).decode()
            box = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg)[1].split()]
            if moved := re.search(r'<g[^>]*transform="translate\(([-\d.]+)[ ,]+([-\d.]+)\)"', svg):
                box[0], box[1] = box[0] - float(moved[1]), box[1] - float(moved[2])
            rule = ' fill-rule="evenodd"' if "evenodd" in svg else ""
            self.defs[key] = (" ".join(re.findall(r'<path[^>]*?\sd="([^"]+)"', svg)), box, rule)
        return key, self.defs[key][1]

    def node(self, x, y, r, icon, lane, start):
        color = self.lanes[lane]
        mark = max(("#0d1117", "#ffffff"), key=lambda c: contrast(c, color))
        self.add(f'<g{self.cue("n", start)}><circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}"/>')
        if icon.startswith("="):
            glyphs, w, k = self.shape(icon[1:], 700, r * (0.9 if len(icon) < 4 else 0.74))
            self.add(f'<g fill="{mark}" transform="translate({x - w / 2:.1f} {y + r * 0.27:.1f}) scale({k:.4f})">{glyphs}</g></g>')
            return
        key, (bx, by, bw, bh) = self.logo(icon)
        k = r * (1.36 if bw > bh * 1.5 else 1.14) / max(bw, bh)
        self.add(f'<use href="#{key}" fill="{mark}" transform="translate({x - (bx + bw / 2) * k:.2f} {y - (by + bh / 2) * k:.2f}) scale({k:.4f})"/></g>')

    def stroke(self, d, color, width, start=0.0, took=0.0):
        self.add(f'<path{self.cue("s", start, took)} pathLength="1" d="{d}" stroke="{color}" stroke-width="{width:.2f}"/>')

    def ribbon(self, line, outer, w, start=0.0, took=0.85):
        lane = w / len(self.lanes)
        self.stroke(line.d, self.t["page"], w + 1.6, start, took)
        for i, color in enumerate(self.lanes):
            self.stroke(line.lane(outer * (w / 2 - lane * (i + 0.5))).d, color, lane - 0.6, start + i * 0.035, took)

    def ring(self, x, y, w, start=0.0):
        """A commit: the dot on each i."""
        self.add(
            f'<g{self.cue("n", start)}><circle cx="{x:.1f}" cy="{y:.1f}" r="{w * 0.37:.1f}" stroke="{self.t["page"]}" stroke-width="{w * 0.26 + 1.6:.1f}"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{w * 0.37:.1f}" stroke="{self.dot}" stroke-width="{w * 0.26:.1f}"/></g>'
        )

    def word(self, word, x, base, w, tall, gap, start, step=0.08):
        for n, ch in enumerate(word):
            lines, width = letter(ch, x, base, w, tall)
            for i, (line, outer) in enumerate(lines):
                self.ribbon(line, outer, w, start + n * step + i * 0.1)
            if ch == "i":
                self.ring(x + w / 2, base - tall * 1.115 - w / 2, w, start + n * step + 0.55)
            x += width + gap

    def stack(self, tail, w, place, start, speed, size):
        """Runs each color down the tail of the g, then out along its own rows of tools."""
        lane, routes = w / len(STACK), []
        for i, (title, tools) in enumerate(STACK.items()):
            routes += [(i, *row) for row in place(i, title, list(tools.items()), lambda i=i: tail.lane(w / 2 - lane * (i + 0.5)))]
        for i, line, _ in routes:
            self.stroke(line.d, self.t["page"], size + 1.4, start, line.length / speed)
        for i, line, _ in reversed(routes):
            self.stroke(line.d, self.lanes[i], size, start + i * 0.035, line.length / speed)
        if self.moving:  # one commit runs down every branch, then everything rests
            for n, (i, line, _) in enumerate(routes):
                cue = self.cue("c", 2.4 + n * 0.6 / len(routes), line.length / speed)
                self.add(f'<path{cue} pathLength="1" d="{line.d}" stroke="{self.dot}" stroke-width="{size * 1.5:.1f}"/>')
        for i, line, stops in routes:
            took = line.length / speed
            for run, x, y, r, icon, labels in stops:
                at = start + i * 0.035 + took * when(min(1, run / line.length))
                self.node(x, y, r, icon, i, at)
                for lx, ly, label, points in labels:
                    self.text(lx, ly, label, points, middle=True, start=at + 0.08)

    def save(self, name, height, shown=1.0):
        shapes = [(k, v, "") if isinstance(v, str) else (k, v[0], v[2]) for k, v in self.defs.items() if v]
        defs = "".join(f'<path id="{k}"{rule} d="{d}"/>' for k, d, rule in shapes)
        css = f"<style>{MOTION}</style>" if self.moving else ""
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {height:.0f}" '
            f'width="{self.width * shown:.0f}" height="{height * shown:.0f}" fill="none">{css}<defs>{defs}</defs>{"".join(self.body)}</svg>'
        )
        (HERE / name).write_text(re.sub(r'<(path|circle)[^>]*stroke="none"[^>]*/>', "", svg))
        print(f"{name:26}{len(svg) / 1024:6.0f} KB")


# Everything is visible without these rules: they only say what happens on the way there.
MOTION = (
    f".s{{animation:s var(--t) cubic-bezier{EASE} var(--w) backwards}}"
    "@keyframes s{from{stroke-dasharray:1 2;stroke-dashoffset:1.001}to{stroke-dasharray:1 2;stroke-dashoffset:0}}"
    ".n{transform-box:fill-box;transform-origin:center;animation:n .4s cubic-bezier(.3,1.5,.5,1) var(--w) backwards}"
    "@keyframes n{from{transform:scale(0)}}"
    ".f{animation:f .5s ease-out var(--w) backwards}@keyframes f{from{opacity:0}}"
    ".c{stroke-linecap:round;stroke-dasharray:.0001 2;opacity:0;animation:c var(--t) cubic-bezier(.45,0,.55,1) var(--w)}"
    "@keyframes c{0%{stroke-dashoffset:0;opacity:0}8%,92%{opacity:1}to{stroke-dashoffset:-1;opacity:0}}"
    "@media(prefers-reduced-motion:reduce){*{animation:none!important}}"
)


def contrast(a, b):
    def light(c):
        r, g, b = (int(c[i : i + 2], 16) / 255 for i in (1, 3, 5))
        lin = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b) + 0.05

    hi, lo = sorted((light(a), light(b)), reverse=True)
    return hi / lo


def when(share):
    """When a line drawn with EASE has covered this share of its length, as a share of its time."""
    x1, y1, x2, y2 = EASE
    curve = lambda a, b, s: 3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s**3
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if curve(y1, y2, mid) < share else (lo, mid)
    return curve(x1, x2, lo)


def branch(line, y, radius, end):
    """Follows a lane down to y, turns right along the row, and returns how to measure along it."""
    down = list(line.walk())[-1][2]
    line.go(y - radius - down).turn(90, radius)
    run, x, *_ = list(line.walk())[-1]
    line.go(end - x)
    return lambda at: run + at - x


# ---------------------------------------------------------------- the pictures


def wide(theme):
    art, w, tall, base = Art(846, theme), 28, 104, 146
    [(bowl, outer)], width = letter("g", 2, base, w, tall)
    tail = Line(2 + width - w / 2, base - tall, 90).go(tall + 14).turn(-90, 30).go(14).turn(90, 30)
    x0, step, r, first, pitch = 184, 49.4, 16, 302, 82

    def place(i, title, tools, lane):
        y, line = first + i * pitch, lane()
        along = branch(line, y, 18, x0 + (len(tools) - 1) * step)
        art.text(50, y - 11, title, 14.5, 600, start=0.9 + i * 0.12)
        stops = []
        for n, (label, icon) in enumerate(tools):
            x = x0 + n * step
            stops.append((along(x), x, y, r, icon, [(x, y - r - 8 if n % 2 else y + r + 17, label, 12.5)]))
        return [(line, stops)]

    art.ribbon(bowl, outer, w)
    art.stack(tail, w, place, 0.2, 640, w / len(STACK) - 0.6)
    art.word("itmotion", 2 + width + 11, base, w, tall, 11, 0.08)
    art.text(124, base + 47, HELLO, 21, 600, start=0.8)
    art.text(124, base + 74, ABOUT, 16.5, color="soft", start=0.95)
    art.save(f"hero-{theme}.svg", first + (len(STACK) - 1) * pitch + 44)


def narrow(theme):
    art, w, tall, base = Art(340, theme), 14, 52, 75
    [(bowl, outer)], width = letter("g", 1, base, w, tall)
    tail = Line(1 + width - w / 2, base - tall, 90).go(tall + 7).turn(-90, 15).go(8).turn(90, 15)
    x0, step, r, at = 48, 66, 14, [252]

    def place(i, title, tools, lane):
        art.text(32, at[0], title, 14, 600, start=0.9 + i * 0.1)
        y, rows = at[0] + 28, []
        for n in range(0, len(tools), 5):
            row, line, stops, tallest = tools[n : n + 5], lane(), [], 1
            along = branch(line, y, 11, x0 + (len(row) - 1) * step)
            for m, (label, icon) in enumerate(row):
                x = x0 + m * step
                lines = label.split(" ") if art.shape(label, 500, 11.8)[1] > step else [label]
                tallest = max(tallest, len(lines))
                stops.append((along(x), x, y, r, icon, [(x, y + r + 15 + k * 13, part, 11.8) for k, part in enumerate(lines)]))
            rows.append((line, stops))
            y += 50 + 13 * tallest
        at[0] = y + 6
        return rows

    art.ribbon(bowl, outer, w)
    art.stack(tail, w, place, 0.2, 900, w / len(STACK))
    art.word("it", 1 + width + 5.5, base, w, tall, 5.5, 0.08)
    art.word("motion", 32, base + 86, w, tall, 5.5, 0.24)
    hello, about = HELLO.split(", "), ABOUT.replace("self-hosted, ", "self-hosted,|").split("|")
    art.text(140, base - 24, hello[0] + ",", 17, 600, start=0.8)
    art.text(140, base - 2, hello[1], 17, 600, start=0.8)
    for n, part in enumerate(about):
        art.text(32, base + 114 + n * 20, part, 14, color="soft", start=0.95)
    art.save(f"hero-narrow-{theme}.svg", at[0] - 34, shown=400 / 340)


def outline(points, radius):
    """A closed clockwise shape with rounded corners, as a Line that starts halfway along its first edge."""
    n = len(points)
    angle = lambda i: math.degrees(math.atan2(points[(i + 1) % n][1] - points[i % n][1], points[(i + 1) % n][0] - points[i % n][0]))
    bend = [(angle(i) - angle(i - 1)) % 360 for i in range(n)]  # at each corner
    trim = [radius * math.tan(math.radians(b / 2)) for b in bend]
    side = [math.dist(points[i], points[(i + 1) % n]) - trim[i] - trim[(i + 1) % n] for i in range(n)]
    (x0, y0), (x1, y1) = points[0], points[1]
    k = (trim[0] + side[0] / 2) / math.dist(points[0], points[1])
    line = Line(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, angle(0)).go(side[0] / 2)
    for i in range(1, n):
        line.turn(-bend[i], radius).go(side[i])
    return line.turn(-bend[0], radius).go(side[0] / 2)


def icons():
    """Small project icons, bent from the same ribbon as the letters."""

    def icon(name, *ribbons, dots=(), steam=()):
        art = Art(57, "icon", moving=False)  # the spare room on the right is the gap before the name
        for line, outer, w in ribbons:
            art.ribbon(line, outer, w)
        for x, y, w in dots:
            art.ring(x, y, w)
        for x in steam:
            art.stroke(Line(x, 14, 270).turn(50, 4).turn(-100, 4).turn(50, 4).d, art.dot, 2.4)
        art.save(f"{name}.svg", 48)

    icon("ntfy-me-mcp", (Line(3, 37, 0).go(1).turn(90, 7).go(10).turn(-180, 13).go(10).turn(90, 7).go(1), 1, 12), dots=[(24, 39, 13)])
    tilt = lambda x, y, c=math.sqrt(0.5): (28 + (x + y) * c, 20 + (y - x) * c)
    tag = outline([tilt(*p) for p in ((-17.5, -12.5), (8.4, -12.5), (21.3, 0), (8.4, 12.5), (-17.5, 12.5))], 5.5)
    icon("dumbassets", (tag, 1, 9), dots=[(*tilt(6, 0), 10)])
    icon("dumbterm", (Line(6, 9, 45).go(14).turn(-90, 6.5).go(14), 1, 12), (Line(27, 38, 0).go(18), 1, 12))
    icon("coffee", (Line(7, 19, 90).go(11).turn(180, 11.5).go(11), -1, 11), (Line(36.4, 25, 0).go(1).turn(-180, 5).go(1), 1, 6), steam=(13, 18.5, 24))


def describe():
    """Lists the same tools in the README, for screen readers and for when the picture doesn't load."""
    readme = HERE.parent / "README.md"
    tools = " ".join(f"{title}: {', '.join(row)}." for title, row in STACK.items())
    if readme.exists():
        readme.write_text(re.sub(r'(alt="gitmotion\. )[^"]*', lambda m: f"{m[1]}{HELLO} {ABOUT} {tools}", readme.read_text(), count=1))


if __name__ == "__main__":
    for theme in ("dark", "light"):
        wide(theme)
        narrow(theme)
    icons()
    describe()
    (HERE / "blank.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
