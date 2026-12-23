#!/usr/bin/env python3
"""Draw the owner's public GitHub activity as the pages of an IC datasheet.

The account is treated as one device, ``<OWNER>-<N>``, where N is the number of
public, non-fork repositories. Five SVG pages are written, each in a light and
a dark variant, for the GitHub Pages site to embed:

1. ``cover``    — part number, features, SOIC pin configuration (one pin per
                  repository) and an electrical characteristics table
2. ``blocks``   — functional block diagram: repositories grouped into domains,
                  hung off the Nix environment bus
3. ``timing``   — monthly commit activity per repository as High/Low waveforms
4. ``ratings``  — absolute maximum ratings (open issues, peak commit rate, ...)
5. ``ordering`` — how the ordering code is put together

Sources:

- repository metadata and open issue / pull request counts: the GitHub search
  API (``search/repositories`` and ``search/issues``)
- commit history: a commits-only clone (``--filter=tree:0``) of each
  repository's default branch, read with ``git log``

With ``--readme``, the same figures are also written into the profile README
as a register map in plain Markdown (see ``regmap``), because GitHub shows an
SVG in a README only as an image.

Every figure on the pages is computed from those sources; nothing is typed in
by hand. Only the Python standard library is used. Network access is confined
to the ``fetch_*`` helpers; everything else is pure and unit-testable.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence
from xml.sax.saxutils import escape

API_ROOT = "https://api.github.com"
GIT_ROOT = "https://github.com"
USER_AGENT = "sabas0ba-datasheet-builder"
PER_PAGE = 100
MAX_PAGES = 10  # search returns at most 1000 results anyway

WINDOW_MONTHS = 12  # longest observation window, in calendar months
CONCURRENT_DAYS = 30  # a repository with a commit this recent counts as running
MAX_PINS = 16  # SOIC-16
MAX_TIMING_ROWS = 40
MAX_BLOCK_NAMES = 6

PAGES = ("cover", "blocks", "timing", "ratings", "ordering")

# --------------------------------------------------------------------------- #
# Domain classification
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Domain:
    code: str  # two letters, used in the ordering code
    title: str  # block title on the diagram
    application: str  # line in the "Applications" list on the cover
    topics: frozenset[str] = frozenset()
    language: str = ""  # matches the primary language when topics do not


# Checked in order; the first domain whose topics (or language) match wins.
# Topics come first because they are what the author chose to say about a
# project. The order settles overlaps: a 3D-printed case for an FPGA board is a
# CAD project, and a compiler that targets RV32 is a compiler project.
DOMAINS: tuple[Domain, ...] = (
    Domain(
        "VR", "VRChat", "VRChat avatars, worlds and tooling",
        frozenset({"vrchat", "vrchat-avatars", "vrchat-worlds", "vrchat-tool",
                   "openvr", "steamvr", "vpm"}),
    ),
    Domain(
        "CD", "PCB / CAD", "Circuit boards, CAD and 3D printing",
        frozenset({"kicad", "kicad-pcb", "kicad-library", "pcb", "cad",
                   "3dcad", "3dmodel", "3d-printing", "3dprinting", "stl",
                   "stl-files", "housing"}),
    ),
    Domain(
        "CC", "Compiler / Build", "Compilers and build systems",
        frozenset({"compiler", "bootstrap", "selfhosted", "build",
                   "build-tool", "build-tools"}),
    ),
    Domain(
        "RV", "CPU / FPGA", "CPU cores, emulators and FPGA",
        frozenset({"fpga", "hdl", "veryl", "risc-v", "riscv", "riscv32",
                   "rv32i", "vivado", "tangnano9k"}),
    ),
    Domain(
        "NX", "Nix environment", "Reproducible Nix environments",
        frozenset({"nix", "nixos", "nix-flake"}),
    ),
    Domain("RS", "Rust tools", "Tools written in Rust", language="Rust"),
)
UTILITIES = Domain("UT", "Utilities", "Web and desktop utilities")
BUS_CODE = "NX"  # this domain is drawn as the bus, not as a block

LANGUAGE_CODES = {
    "C": "CL", "C#": "CS", "C++": "CP", "Go": "GO", "HTML": "HT", "Java": "JV",
    "JavaScript": "JS", "MoonBit": "MB", "Nix": "NX", "PowerShell": "PS",
    "Python": "PY", "Rust": "RS", "Scala": "SC", "Shell": "SH",
    "SystemVerilog": "SV", "TypeScript": "TS", "Verilog": "VG", "Veryl": "VL",
    "Zig": "ZG",
}


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Repo:
    name: str
    description: str = ""
    language: str = ""
    topics: tuple[str, ...] = ()
    created_at: str = ""
    pushed_at: str = ""
    stars: int = 0


@dataclass(frozen=True)
class Activity:
    """One repository's non-bot commits."""

    monthly: Mapping[str, int] = field(default_factory=dict)  # "YYYY-MM" -> commits
    last_commit: Optional[datetime] = None


@dataclass(frozen=True)
class Source:
    """Everything the pages are drawn from."""

    owner: str
    tagline: str
    as_of: datetime
    repos: tuple[Repo, ...]
    activity: Mapping[str, Activity]
    open_issues: int
    open_prs: int


@dataclass(frozen=True)
class Theme:
    name: str
    paper: str
    ink: str
    muted: str
    rule: str  # hairlines inside tables and grids


LIGHT = Theme("light", paper="#ffffff", ink="#111111", muted="#5f6368", rule="#c8c8c8")
DARK = Theme("dark", paper="#0d1117", ink="#e6edf3", muted="#9ba4ae", rule="#3a414a")
THEMES = (LIGHT, DARK)


# --------------------------------------------------------------------------- #
# Pure logic: parsing and figures
# --------------------------------------------------------------------------- #


def parse_repositories(items: Iterable[dict]) -> list[Repo]:
    """Turn search results into Repo objects, dropping forks and private ones."""
    repos: list[Repo] = []
    for item in items:
        if item.get("fork") or item.get("private"):
            continue
        topics = tuple(t for t in item.get("topics") or [] if isinstance(t, str))
        repos.append(
            Repo(
                name=item.get("name", ""),
                description=(item.get("description") or "").strip(),
                language=item.get("language") or "",
                topics=topics,
                created_at=item.get("created_at") or "",
                pushed_at=item.get("pushed_at") or "",
                stars=int(item.get("stargazers_count") or 0),
            )
        )
    return sorted(repos, key=lambda r: r.name.lower())


def parse_time(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def is_bot(name: str, email: str) -> bool:
    return name.endswith("[bot]") or "[bot]@" in email


def parse_git_log(text: str) -> list[datetime]:
    """Read ``git log --format=%cI%x09%an%x09%ae`` output; return non-bot commit times."""
    times: list[datetime] = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        when, name, email = parts
        if is_bot(name, email):
            continue
        stamp = parse_time(when)
        if stamp is not None:
            times.append(stamp)
    return times


def month_key(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m")


def window_months(as_of: datetime, first: Optional[str] = None,
                  length: int = WINDOW_MONTHS) -> list[str]:
    """Return the calendar months of the observation window, oldest first.

    The window ends with the month of ``as_of`` and spans at most ``length``
    months. It starts no earlier than ``first`` (the month of the first
    commit), so months before the account had any history are not counted.
    """
    year, month = as_of.year, as_of.month
    keys: list[str] = []
    for _ in range(length):
        key = f"{year:04d}-{month:02d}"
        if keys and first is not None and key < first:
            break
        keys.append(key)
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return keys[::-1]


def summarize_commits(times: Sequence[datetime]) -> Activity:
    monthly: dict[str, int] = {}
    for stamp in times:
        key = month_key(stamp)
        monthly[key] = monthly.get(key, 0) + 1
    return Activity(monthly=monthly, last_commit=max(times) if times else None)


def classify(repo: Repo) -> Domain:
    topics = {t.lower() for t in repo.topics}
    for domain in DOMAINS:
        if topics & domain.topics:
            return domain
    for domain in DOMAINS:
        if domain.language and repo.language == domain.language:
            return domain
    return UTILITIES


def language_code(language: str) -> str:
    if language in LANGUAGE_CODES:
        return LANGUAGE_CODES[language]
    letters = "".join(c for c in language.upper() if c.isalnum())
    return (letters + "XX")[:2]


@dataclass(frozen=True)
class Figures:
    """Every number shown on the pages, derived from a Source."""

    count: int
    months: tuple[str, ...]
    domains: tuple[tuple[Domain, tuple[str, ...]], ...]  # every domain, in DOMAINS order
    languages: tuple[tuple[str, int], ...]  # (language, repos), most first
    window_commits: Mapping[str, int]  # repo -> commits inside the window
    month_totals: tuple[int, ...]  # all repos, per window month
    month_active: tuple[int, ...]  # repos with a commit, per window month
    ages_days: tuple[int, ...]
    idle_days: tuple[int, ...]
    topics_per_repo: tuple[int, ...]
    concurrent: int
    peak_single: tuple[int, str, str]  # (commits, repo, month)
    no_description: int
    stars: int
    open_issues: int
    open_prs: int

    @property
    def primary_language(self) -> str:
        return self.languages[0][0] if self.languages else ""

    @property
    def primary_domain(self) -> Domain:
        blocks = [(d, names) for d, names in self.domains
                  if d.code not in (BUS_CODE, UTILITIES.code) and names]
        if not blocks:
            return UTILITIES
        return max(
            blocks,
            key=lambda item: (len(item[1]),
                              sum(self.window_commits.get(n, 0) for n in item[1])),
        )[0]

    @property
    def window_total(self) -> int:
        return sum(self.month_totals)

    @property
    def active_repos(self) -> int:
        return sum(1 for v in self.window_commits.values() if v)


def compute_figures(source: Source) -> Figures:
    repos = source.repos
    first = min((m for a in source.activity.values() for m in a.monthly), default=None)
    months = tuple(window_months(source.as_of, first))
    names = [r.name for r in repos]

    def activity(name: str) -> Activity:
        return source.activity.get(name, Activity())

    window_commits = {n: sum(activity(n).monthly.get(m, 0) for m in months) for n in names}
    month_totals = tuple(sum(activity(n).monthly.get(m, 0) for n in names) for m in months)
    month_active = tuple(sum(1 for n in names if activity(n).monthly.get(m, 0)) for m in months)

    grouped: dict[str, list[str]] = {d.code: [] for d in (*DOMAINS, UTILITIES)}
    for repo in repos:
        grouped[classify(repo).code].append(repo.name)
    # Within a block, the busiest repositories come first.
    domains = tuple(
        (d, tuple(sorted(grouped[d.code], key=lambda n: (-window_commits[n], n.lower()))))
        for d in (*DOMAINS, UTILITIES)
    )

    counts: dict[str, int] = {}
    for repo in repos:
        if repo.language:
            counts[repo.language] = counts.get(repo.language, 0) + 1
    # Ties between languages go to the one with more commits in the window.
    lang_commits = {
        lang: sum(window_commits[r.name] for r in repos if r.language == lang)
        for lang in counts
    }
    languages = tuple(sorted(counts.items(),
                             key=lambda kv: (-kv[1], -lang_commits[kv[0]], kv[0])))

    as_of = source.as_of
    ages, idles = [], []
    for repo in repos:
        created = parse_time(repo.created_at)
        pushed = parse_time(repo.pushed_at)
        if created:
            ages.append(max(0, (as_of - created).days))
        if pushed:
            idles.append(max(0, (as_of - pushed).days))

    cutoff = as_of - timedelta(days=CONCURRENT_DAYS)
    concurrent = sum(
        1 for n in names
        if activity(n).last_commit is not None and activity(n).last_commit >= cutoff
    )

    peak = (0, "", "")
    for name in sorted(names, key=str.lower):
        for month in months:
            value = activity(name).monthly.get(month, 0)
            if value > peak[0]:
                peak = (value, name, month)

    return Figures(
        count=len(repos),
        months=months,
        domains=domains,
        languages=languages,
        window_commits=window_commits,
        month_totals=month_totals,
        month_active=month_active,
        ages_days=tuple(sorted(ages)),
        idle_days=tuple(sorted(idles)),
        topics_per_repo=tuple(sorted(len(r.topics) for r in repos)),
        concurrent=concurrent,
        peak_single=peak,
        no_description=sum(1 for r in repos if not r.description),
        stars=sum(r.stars for r in repos),
        open_issues=source.open_issues,
        open_prs=source.open_prs,
    )


def part_number(owner: str, figures: Figures) -> str:
    return f"{owner.upper()}-{figures.count}"


def ordering_fields(owner: str, figures: Figures) -> list[tuple[str, str, str]]:
    """The ordering code, field by field: (code, field name, meaning)."""
    family = family_code(owner)
    domain = figures.primary_domain
    language = figures.primary_language
    has_bus = any(d.code == BUS_CODE and names for d, names in figures.domains)
    return [
        (family, "Family", owner),
        (domain.code, "Primary domain", f"{domain.title} (most repositories)"),
        (language_code(language) if language else "XX", "Primary language",
         language or "none"),
        ("NX" if has_bus else "XX", "Environment",
         "Nix environment bus" if has_bus else "no Nix environment"),
        (str(figures.count), "Repositories", "public, non-fork"),
    ]


def family_code(owner: str) -> str:
    """The initial letter and the first consonant after it: sabas0ba -> SB."""
    letters = [c for c in owner.upper() if c.isalpha()]
    if not letters:
        return "XX"
    rest = [c for c in letters[1:] if c not in "AEIOU"]
    return letters[0] + (rest[0] if rest else "X")


def ordering_code(owner: str, figures: Figures) -> str:
    f = [code for code, _, _ in ordering_fields(owner, figures)]
    return f"{f[0]}{f[1]}-{f[2]}{f[3]}-{f[4]}"


def pin_repos(figures: Figures, repos: Sequence[Repo]) -> list[str]:
    """Pick the repositories that get a pin: busiest in the window, then most recent."""
    pushed = {r.name: r.pushed_at for r in repos}
    ranked = sorted(
        (r.name for r in repos),
        key=lambda n: (-figures.window_commits.get(n, 0), _neg_time(pushed[n]), n.lower()),
    )
    count = min(MAX_PINS, len(ranked) - len(ranked) % 2)
    return ranked[:max(count, 0)]


def _neg_time(value: str) -> float:
    stamp = parse_time(value)
    return -stamp.timestamp() if stamp else 0.0


def timing_rows(figures: Figures, source: Source) -> list[str]:
    """Repositories with a commit in the window, most recently active first."""
    def last(name: str) -> float:
        stamp = source.activity.get(name, Activity()).last_commit
        return stamp.timestamp() if stamp else 0.0

    active = [n for n, v in figures.window_commits.items() if v]
    return sorted(active, key=lambda n: (-last(n), n.lower()))


def stats3(values: Sequence[int]) -> tuple[str, str, str]:
    """MIN / TYP / MAX cells, TYP being the median."""
    if not values:
        return ("–", "–", "–")
    median = statistics.median(values)
    typ = f"{median:g}" if median != int(median) else str(int(median))
    return (str(min(values)), typ, str(max(values)))


def month_label(key: str) -> str:
    return datetime.strptime(key, "%Y-%m").strftime("%b %Y")


# --------------------------------------------------------------------------- #
# SVG drawing
# --------------------------------------------------------------------------- #

WIDTH = 880
MARGIN = 36
CONTENT = WIDTH - 2 * MARGIN
SANS = ("'Helvetica Neue', Helvetica, Arial, 'Liberation Sans', "
        "'DejaVu Sans', sans-serif")
MONO = ("ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', "
        "'DejaVu Sans Mono', monospace")
MONO_ADVANCE = 0.6  # character width of the monospace face, in em
ROOT_CLASS = "datasheet-page"  # scopes the embedded style rules
QUOTE = {'"': "&quot;"}  # extra entities for attribute values


def repo_url(owner: str, name: str) -> str:
    return f"{GIT_ROOT}/{owner}/{name}"


def _num(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


class Canvas:
    """Accumulates SVG elements in one theme's colours."""

    def __init__(self, theme: Theme) -> None:
        self.theme = theme
        self.parts: list[str] = []

    def color(self, role: str) -> str:
        return getattr(self.theme, role)

    def line(self, x1, y1, x2, y2, width=1.0, role="ink", dash: str = "") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{_num(x1)}" y1="{_num(y1)}" x2="{_num(x2)}" y2="{_num(y2)}" '
            f'stroke="{self.color(role)}" stroke-width="{_num(width)}"{extra}/>'
        )

    def rect(self, x, y, w, h, width=1.0, role="ink", fill: str = "none") -> None:
        fill_value = self.color(fill) if fill != "none" else "none"
        self.parts.append(
            f'<rect x="{_num(x)}" y="{_num(y)}" width="{_num(w)}" height="{_num(h)}" '
            f'fill="{fill_value}" stroke="{self.color(role)}" stroke-width="{_num(width)}"/>'
        )

    def path(self, d: str, width=1.0, role="ink", fill: str = "none") -> None:
        fill_value = self.color(fill) if fill != "none" else "none"
        self.parts.append(
            f'<path d="{d}" fill="{fill_value}" stroke="{self.color(role)}" '
            f'stroke-width="{_num(width)}" stroke-linejoin="miter"/>'
        )

    def circle(self, cx, cy, r, width=1.0, role="ink", fill: str = "none") -> None:
        fill_value = self.color(fill) if fill != "none" else "none"
        self.parts.append(
            f'<circle cx="{_num(cx)}" cy="{_num(cy)}" r="{_num(r)}" '
            f'fill="{fill_value}" stroke="{self.color(role)}" stroke-width="{_num(width)}"/>'
        )

    def text(self, x, y, value: str, size=12.0, mono=False, bold=False,
             anchor="start", role="ink", italic=False, symbol=False,
             href: str = "") -> None:
        """Draw ``value``; with ``href``, the text is also a link to it.

        A link only works where the SVG is part of the page (inline); loaded
        through ``<img>``, as the README does, it is drawn the same and inert.
        """
        attrs = [f'x="{_num(x)}"', f'y="{_num(y)}"', f'font-size="{_num(size)}"',
                 f'fill="{self.color(role)}"']
        if mono:
            attrs.append('class="m"')
        if bold:
            attrs.append('font-weight="700"')
        if italic:
            attrs.append('font-style="italic"')
        if anchor != "start":
            attrs.append(f'text-anchor="{anchor}"')
        body = _symbol(value) if symbol else escape(value)
        element = f'<text {" ".join(attrs)}>{body}</text>'
        if href:
            element = f'<a href="{escape(href, QUOTE)}">{element}</a>'
        self.parts.append(element)


def _symbol(value: str) -> str:
    """Escape ``value``, setting ``X_SUB`` in its first word as X with subscript SUB."""
    word, sep, rest = value.partition(" ")
    if "_" not in word:
        return escape(value)
    head, sub = word.split("_", 1)
    return (f'{escape(head)}<tspan baseline-shift="sub" font-size="70%">'
            f'{escape(sub)}</tspan>{escape(sep + rest)}')


def wrap_names(lead: str, names: Sequence[str], chars: int) -> list[str]:
    """Break ``lead`` followed by comma-separated ``names`` into lines of ``chars``."""
    lines, current = [], lead
    for i, name in enumerate(names):
        token = name + ("," if i < len(names) - 1 else "")
        if len(current) + 1 + len(token) > chars:
            lines.append(current)
            current = token
        else:
            current = f"{current} {token}"
    lines.append(current)
    return lines


def fit(value: str, chars: int) -> str:
    return value if len(value) <= chars else value[: chars - 1] + "…"


def document(theme: Theme, height: float, title: str, body: Sequence[str]) -> str:
    # The style rules are scoped to the root's class, so a page that inlines
    # the SVG keeps its own text styling. role="group" rather than "img", so
    # the links stay reachable once inlined.
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" class="{ROOT_CLASS}" width="{WIDTH}" '
        f'height="{_num(height)}" viewBox="0 0 {WIDTH} {_num(height)}" role="group" '
        f'aria-label="{escape(title, QUOTE)}">\n'
        f"<title>{escape(title)}</title>\n"
        f"<style>.{ROOT_CLASS} text{{font-family:{SANS}}} "
        f".{ROOT_CLASS} .m{{font-family:{MONO}}}</style>\n"
        f'<rect width="{WIDTH}" height="{_num(height)}" fill="{theme.paper}"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


@dataclass
class Page:
    owner: str
    figures: Figures
    source: Source
    number: int
    canvas: Canvas

    @property
    def part(self) -> str:
        return part_number(self.owner, self.figures)

    def header(self) -> float:
        c = self.canvas
        rev = self.source.as_of.strftime("%Y.%m.%d")
        c.text(MARGIN, 38, self.owner, size=14, bold=True)
        c.text(WIDTH - MARGIN, 38, self.part, size=14, mono=True, bold=True, anchor="end")
        c.text(MARGIN, 54, f"github.com/{self.owner}", size=10, role="muted",
               href=f"{GIT_ROOT}/{self.owner}")
        c.text(WIDTH - MARGIN, 54,
               f"{ordering_code(self.owner, self.figures)} – Rev. {rev}",
               size=10, mono=True, role="muted", anchor="end")
        c.line(MARGIN, 63, WIDTH - MARGIN, 63, width=2)
        return 92

    def footer(self, y: float) -> float:
        c = self.canvas
        c.line(MARGIN, y, WIDTH - MARGIN, y, width=1)
        c.text(MARGIN, y + 16,
               f"Drawn from public GitHub data as of {self.source.as_of:%Y-%m-%d}.",
               size=10, role="muted")
        c.text(WIDTH - MARGIN, y + 16, f"Page {self.number} of {len(PAGES)}",
               size=10, role="muted", anchor="end")
        return y + 30

    def section(self, y: float, number: str, title: str, x: float = MARGIN) -> float:
        self.canvas.text(x, y, f"{number}  {title}", size=15, bold=True)
        return y + 22

    def caption(self, y: float, label: str, text: str) -> float:
        c = self.canvas
        c.text(WIDTH / 2, y, f"{label}. {text}", size=11, role="muted", anchor="middle")
        return y + 18


@dataclass(frozen=True)
class Column:
    title: str
    width: float
    align: str = "start"  # start | middle | end
    mono: bool = False
    symbol: bool = False  # cells are symbols such as N_REPO


def draw_table(c: Canvas, x: float, y: float, columns: Sequence[Column],
               rows: Sequence[Sequence[str]], row_height: float = 22) -> float:
    """Draw a ruled table (heavy top and bottom rules, hairlines between rows)."""
    total = sum(col.width for col in columns)
    c.line(x, y, x + total, y, width=1.5)
    head_y = y + 16
    cursor = x
    for col in columns:
        tx = _cell_x(cursor, col)
        c.text(tx, head_y, col.title, size=10.5, bold=True, anchor=col.align)
        cursor += col.width
    y += row_height
    c.line(x, y, x + total, y, width=1)
    for index, row in enumerate(rows):
        cursor = x
        base = y + 15
        for col, cell in zip(columns, row):
            c.text(_cell_x(cursor, col), base, cell, size=11, mono=col.mono,
                   anchor=col.align, symbol=col.symbol)
            cursor += col.width
        y += row_height
        if index < len(rows) - 1:
            c.line(x, y, x + total, y, width=0.75, role="rule")
    c.line(x, y, x + total, y, width=1.5)
    return y


def _cell_x(left: float, col: Column) -> float:
    if col.align == "middle":
        return left + col.width / 2
    if col.align == "end":
        return left + col.width - 6
    return left + 6


# ---- page 1: cover -------------------------------------------------------- #


def render_cover(page: Page) -> float:
    c, f, src = page.canvas, page.figures, page.source
    y = page.header()
    c.text(MARGIN, y + 20, page.part, size=34, mono=True, bold=True)
    subtitle = src.tagline or f"github.com/{page.owner}"
    c.text(MARGIN, y + 46, subtitle, size=16)
    blocks = [d for d, names in f.domains if names and d.code != BUS_CODE]
    c.text(MARGIN, y + 66,
           f"{f.count} public repositories in a SOIC-{len(pin_repos(f, src.repos))} "
           f"package, {len(blocks)} functional blocks", size=12, role="muted")
    c.line(MARGIN, y + 80, WIDTH - MARGIN, y + 80, width=0.75, role="rule")
    top = y + 108

    # Left column: features and applications.
    ly = page.section(top, "1", "Features")
    features = [
        f"{f.count} public repositories, {len(f.languages)} primary languages",
        f"{f.window_total} commits since {month_label(f.months[0])}",
        f"{f.active_repos} repositories active in that window",
        f"Primary language: {f.primary_language or 'none'}",
        f"Primary domain: {f.primary_domain.title}",
    ]
    bus = dict((d.code, names) for d, names in f.domains).get(BUS_CODE, ())
    if bus:
        features.append(f"Nix environment bus ({len(bus)} repositories)")
    for item in features:
        c.text(MARGIN + 4, ly, "•", size=12)
        c.text(MARGIN + 18, ly, item, size=12)
        ly += 19
    ly += 14
    ly = page.section(ly, "2", "Applications")
    for domain in blocks:
        names = dict((d.code, n) for d, n in f.domains)[domain.code]
        c.text(MARGIN + 4, ly, "•", size=12)
        c.text(MARGIN + 18, ly, f"{domain.application} ({len(names)})", size=12)
        ly += 19

    # Right column: pin configuration.
    rx = 432
    ry = page.section(top, "3", "Pin Configuration", x=rx)
    ry = _draw_package(c, rx, ry + 6, pin_repos(f, src.repos), page.part, page.owner)
    c.text(rx + (WIDTH - MARGIN - rx) / 2, ry + 18,
           "Top view. One pin per repository, busiest first.",
           size=11, role="muted", anchor="middle")
    ry += 18

    y = max(ly, ry) + 36
    y = page.section(y, "4", "Electrical Characteristics")
    window = f"{month_label(f.months[0])} – {month_label(f.months[-1])}"
    share = (f"{100 * f.languages[0][1] / f.count:.1f}"
             if f.languages and f.count else "–")
    rows = [
        ["Public repositories", "N_REPO", "forks excluded", "–", str(f.count), "–", "repos"],
        ["Primary languages", "N_LANG", "one per repository", "–", str(len(f.languages)),
         "–", "languages"],
        ["Primary language share", "η_" + language_code(f.primary_language),
         f"{f.primary_language or 'none'}, by repository", "–", share, "–", "%"],
        ["Commit rate", "f_C", window, *stats3(f.month_totals), "commits/mo"],
        ["Active repositories", "N_ACT", "per month, same window", *stats3(f.month_active),
         "repos"],
        ["Repository age", "t_AGE", f"at {src.as_of:%Y-%m-%d}", *stats3(f.ages_days), "days"],
        ["Topics per repository", "N_TOP", "GitHub topics", *stats3(f.topics_per_repo),
         "topics"],
    ]
    columns = [
        Column("PARAMETER", 196), Column("SYMBOL", 74, symbol=True), Column("TEST CONDITIONS", 220),
        Column("MIN", 58, "end"), Column("TYP", 58, "end"), Column("MAX", 58, "end"),
        Column("UNIT", 144),
    ]
    y = draw_table(c, MARGIN, y, columns, rows)
    c.text(MARGIN, y + 18,
           "Commits are counted on each default branch; commits by bots are excluded. "
           "TYP is the median.", size=10, role="muted")
    return page.footer(y + 40)


def _draw_package(c: Canvas, x: float, y: float, names: Sequence[str], part: str,
                  owner: str) -> float:
    """SOIC drawing: pins 1..n/2 down the left, the rest up the right.

    Each pin label links to its repository on GitHub.
    """
    per_side = max(1, len(names) // 2)
    pitch, lead, body_w = 22, 16, 96
    label_size, label_chars = 10.5, 22
    label_w = label_chars * MONO_ADVANCE * label_size
    width = WIDTH - MARGIN - x
    body_x = x + (width - body_w) / 2
    body_h = per_side * pitch + 16
    c.rect(body_x, y, body_w, body_h, width=1.25)
    # Pin-1 notch and dot.
    cx = body_x + body_w / 2
    c.path(f"M {_num(cx - 9)} {_num(y)} A 9 9 0 0 0 {_num(cx + 9)} {_num(y)}", width=1)
    c.circle(body_x + 12, y + 12, 3, width=1, fill="ink")
    # Marking, rotated along the long axis as on a real part.
    c.parts.append(
        f'<text x="{_num(cx)}" y="{_num(y + body_h / 2)}" font-size="12" class="m" '
        f'font-weight="700" fill="{c.color("ink")}" text-anchor="middle" '
        f'dominant-baseline="central" transform="rotate(-90 {_num(cx)} '
        f'{_num(y + body_h / 2)})">{escape(part)}</text>'
    )
    for index, name in enumerate(names):
        left = index < per_side
        row = index if left else len(names) - 1 - index
        py = y + 8 + row * pitch + pitch / 2
        if left:
            c.rect(body_x - lead, py - 3, lead, 6, width=1)
            c.text(body_x - lead - 6, py + 4, fit(name, label_chars), size=label_size,
                   mono=True, anchor="end", href=repo_url(owner, name))
            c.text(body_x + 8, py + 4, str(index + 1), size=9, role="muted")
        else:
            c.rect(body_x + body_w, py - 3, lead, 6, width=1)
            c.text(body_x + body_w + lead + 6, py + 4, fit(name, label_chars),
                   size=label_size, mono=True, href=repo_url(owner, name))
            c.text(body_x + body_w - 8, py + 4, str(index + 1), size=9, role="muted",
                   anchor="end")
    assert label_w > 0
    return y + body_h


# ---- page 2: functional block diagram ------------------------------------ #


def render_blocks(page: Page) -> float:
    c, f = page.canvas, page.figures
    y = page.section(page.header(), "5", "Functional Block Diagram")
    blocks = [(d, n) for d, n in f.domains if d.code != BUS_CODE and n]
    bus_names = dict((d.code, n) for d, n in f.domains).get(BUS_CODE, ())
    top_row, bottom_row = blocks[:3], blocks[3:6]
    extra = blocks[6:]
    assert not extra, "more domains than the diagram has room for"

    gap = 44
    block_w = (CONTENT - 2 * gap) / 3

    def block_height(row) -> float:
        lines = max((min(len(n), MAX_BLOCK_NAMES) + (len(n) > MAX_BLOCK_NAMES)
                     for _, n in row), default=0)
        return 46 + lines * 16 + 8

    def draw_row(row, top: float, height: float, to_bus: float) -> None:
        for i, (domain, names) in enumerate(row):
            bx = MARGIN + i * (block_w + gap)
            c.rect(bx, top, block_w, height, width=1.25)
            c.text(bx + 10, top + 19, domain.title, size=13, bold=True)
            c.text(bx + block_w - 10, top + 19, domain.code, size=12, mono=True,
                   bold=True, anchor="end")
            c.line(bx, top + 28, bx + block_w, top + 28, width=0.75, role="rule")
            ny = top + 44
            for name in names[:MAX_BLOCK_NAMES]:
                c.text(bx + 10, ny, fit(name, 30), size=11, mono=True,
                       href=repo_url(page.owner, name))
                ny += 16
            if len(names) > MAX_BLOCK_NAMES:
                c.text(bx + 10, ny, f"+{len(names) - MAX_BLOCK_NAMES} more", size=11,
                       role="muted")
            # Connection to the bus, marked with its width as on a schematic.
            mx = bx + block_w / 2
            edge = top + height if to_bus > top else top
            c.line(mx, edge, mx, to_bus, width=1.25)
            mid = (edge + to_bus) / 2
            c.line(mx - 5, mid + 5, mx + 5, mid - 5, width=1)
            c.text(mx + 9, mid + 4, str(len(names)), size=10, mono=True)

    top_h = block_height(top_row)
    bus_y = y + 10 + top_h + 44
    draw_row(top_row, y + 10, top_h, bus_y - 4)
    bottom_top = bus_y + 4 + 44
    bottom_h = block_height(bottom_row)
    if bottom_row:
        draw_row(bottom_row, bottom_top, bottom_h, bus_y + 4)

    # The bus: two rails with open arrowheads at both ends.
    left, right = MARGIN + 14, WIDTH - MARGIN - 14
    c.line(left, bus_y - 4, right, bus_y - 4, width=1.25)
    c.line(left, bus_y + 4, right, bus_y + 4, width=1.25)
    c.path(f"M {_num(left)} {_num(bus_y - 10)} L {_num(left - 14)} {_num(bus_y)} "
           f"L {_num(left)} {_num(bus_y + 10)}", width=1.25)
    c.path(f"M {_num(right)} {_num(bus_y - 10)} L {_num(right + 14)} {_num(bus_y)} "
           f"L {_num(right)} {_num(bus_y + 10)}", width=1.25)
    label = "NIX ENV BUS"
    detail = " · ".join(bus_names) if bus_names else "no repository"
    c.text(MARGIN + 2 * block_w + gap * 1.5, bus_y - 12, label, size=11, mono=True,
           bold=True, anchor="middle")
    c.text(MARGIN + 2 * block_w + gap * 1.5, bus_y + 22, detail, size=10.5, mono=True,
           role="muted", anchor="middle")

    y = (bottom_top + bottom_h if bottom_row else bus_y + 30) + 30
    y = page.caption(y, "Figure 5-1",
                     "Repositories grouped by domain; the number on each link is its width.")
    rule = ("Grouping: by GitHub topics, checked in the order VRChat, PCB/CAD, "
            "Compiler/Build, CPU/FPGA, Nix;")
    c.text(WIDTH / 2, y + 2, rule, size=10, role="muted", anchor="middle")
    c.text(WIDTH / 2, y + 16,
           "then Rust by primary language; everything else is a Utility.",
           size=10, role="muted", anchor="middle")
    return page.footer(y + 40)


# ---- page 3: timing diagram ---------------------------------------------- #


def render_timing(page: Page) -> float:
    c, f, src = page.canvas, page.figures, page.source
    y = page.section(page.header(), "6", "Timing Diagram")
    c.text(MARGIN, y, "Monthly commit activity. High: at least one commit that month; "
           "the figure in a pulse is the commit count.", size=11, role="muted")
    y += 26

    rows = timing_rows(f, src)
    shown, hidden = rows[:MAX_TIMING_ROWS], rows[MAX_TIMING_ROWS:]
    label_w = 172
    x0 = MARGIN + label_w
    cell = (WIDTH - MARGIN - x0) / len(f.months)
    pitch, swing = 24, 12
    slant = 3

    # Window dimension line.
    c.line(x0, y, x0, y + 10, width=0.75)
    c.line(WIDTH - MARGIN, y, WIDTH - MARGIN, y + 10, width=0.75)
    c.line(x0, y + 5, WIDTH - MARGIN, y + 5, width=0.75)
    c.path(f"M {_num(x0 + 7)} {_num(y + 1)} L {_num(x0)} {_num(y + 5)} "
           f"L {_num(x0 + 7)} {_num(y + 9)}", width=0.75)
    c.path(f"M {_num(WIDTH - MARGIN - 7)} {_num(y + 1)} L {_num(WIDTH - MARGIN)} "
           f"{_num(y + 5)} L {_num(WIDTH - MARGIN - 7)} {_num(y + 9)}", width=0.75)
    mid = (x0 + WIDTH - MARGIN) / 2
    c.rect(mid - 52, y - 4, 104, 18, width=0, role="paper", fill="paper")
    c.text(mid, y + 9, f"t_WIN = {len(f.months)} mo", size=11, mono=True,
           anchor="middle", symbol=True)
    y += 26

    grid_top = y
    # Clock: one period per month.
    def wave_row(label: str, levels: Sequence[bool], counts: Sequence[int], base: float,
                 bold: bool = False, href: str = "") -> None:
        c.text(x0 - 12, base - swing / 2 + 4, fit(label, 24), size=11, mono=True,
               bold=bold, anchor="end", href=href)
        hi, lo = base - swing, base
        points: list[str] = []
        level = levels[0] if levels else False
        points.append(f"M {_num(x0)} {_num(hi if level else lo)}")
        for i, value in enumerate(levels):
            start = x0 + i * cell
            if i and value != levels[i - 1]:
                points.append(f"L {_num(start + slant)} {_num(hi if value else lo)}")
            points.append(f"L {_num(start + cell)} {_num(hi if value else lo)}")
            if value and counts[i]:
                c.text(start + cell / 2 + 1, hi + 11, str(counts[i]), size=9, mono=True,
                       role="muted", anchor="middle")
        c.path(" ".join(points), width=1.25)

    clk_base = y + swing + 4
    c.text(x0 - 12, clk_base - swing / 2 + 4, "CLK (1/month)", size=11, mono=True,
           bold=True, anchor="end")
    d = [f"M {_num(x0)} {_num(clk_base)}"]
    for i in range(len(f.months)):
        start = x0 + i * cell
        d += [f"L {_num(start + 2)} {_num(clk_base - swing)}",
              f"L {_num(start + cell / 2)} {_num(clk_base - swing)}",
              f"L {_num(start + cell / 2 + 2)} {_num(clk_base)}",
              f"L {_num(start + cell)} {_num(clk_base)}"]
    c.path(" ".join(d), width=1.25)
    y = clk_base + pitch - swing + 6

    for name in shown:
        monthly = src.activity.get(name, Activity()).monthly
        counts = [monthly.get(m, 0) for m in f.months]
        wave_row(name, [v > 0 for v in counts], counts, y + swing,
                 href=repo_url(page.owner, name))
        y += pitch
    grid_bottom = y

    # Month grid and axis.
    for i in range(len(f.months) + 1):
        gx = x0 + i * cell
        c.line(gx, grid_top - 4, gx, grid_bottom, width=0.5, role="rule", dash="2 3")
    for i, key in enumerate(f.months):
        stamp = datetime.strptime(key, "%Y-%m")
        cx = x0 + i * cell + cell / 2
        c.text(cx, grid_bottom + 14, stamp.strftime("%b"), size=10, anchor="middle")
        if i == 0 or stamp.month == 1:
            c.text(cx, grid_bottom + 28, stamp.strftime("%Y"), size=10, role="muted",
                   anchor="middle")
    y = grid_bottom + 50
    if hidden:
        for line in wrap_names(f"{len(hidden)} more active repositories are not shown:",
                               hidden, 120):
            c.text(MARGIN, y - 8, line, size=10, role="muted")
            y += 14
    y = page.caption(y, "Figure 6-1",
                     "Default branches, bot commits excluded, most recently active first.")
    return page.footer(y + 14)


# ---- page 4: absolute maximum ratings ------------------------------------ #


def render_ratings(page: Page) -> float:
    c, f = page.canvas, page.figures
    y = page.section(page.header(), "7", "Absolute Maximum Ratings")
    c.text(MARGIN, y, f"Over the observation window, {month_label(f.months[0])} – "
           f"{month_label(f.months[-1])} (unless otherwise noted)⁽¹⁾", size=11,
           role="muted")
    y += 16
    peak, peak_repo, peak_month = f.peak_single
    rows = [
        ["Concurrent projects (a commit in the last "
         f"{CONCURRENT_DAYS} days)", "N_PAR", "–", str(f.concurrent), "repos"],
        ["Open issues, public repositories", "I_OPEN", "–", str(f.open_issues), "issues"],
        ["Open pull requests, public repositories", "P_OPEN", "–", str(f.open_prs), "PRs"],
        ["Commits in one month, one repository⁽²⁾", "f_PEAK", "–", str(peak),
         "commits/mo"],
        ["Commits in one month, all repositories", "f_SUM", *_minmax(f.month_totals),
         "commits/mo"],
        ["Days since last push, per repository", "t_IDLE", *_minmax(f.idle_days), "days"],
        ["Repositories without a description", "N_NODOC", "–", str(f.no_description),
         "repos"],
        ["Stars received, all repositories", "S_TOT", "–", str(f.stars), "stars"],
    ]
    columns = [Column("PARAMETER", 380), Column("SYMBOL", 110, symbol=True), Column("MIN", 80, "end"),
               Column("MAX", 80, "end"), Column("UNIT", 158)]
    y = draw_table(c, MARGIN, y, columns, rows)
    notes = [
        "(1) Stresses beyond those listed may cause permanent damage to the maintainer. "
        "These are stress ratings only;",
        "     operation at these levels for extended periods is not implied. "
        "Open issues and PRs are counted as of the revision date.",
    ]
    if peak:
        notes.append(f"(2) Reached by {peak_repo} in {month_label(peak_month)}.")
    y += 22
    for note in notes:
        c.text(MARGIN, y, note, size=10, role="muted")
        y += 15
    return page.footer(y + 16)


def _minmax(values: Sequence[int]) -> tuple[str, str]:
    if not values:
        return ("–", "–")
    return (str(min(values)), str(max(values)))


# ---- page 5: ordering information ---------------------------------------- #


def render_ordering(page: Page) -> float:
    c, f, src = page.canvas, page.figures, page.source
    y = page.section(page.header(), "8", "Ordering Information")
    fields = ordering_fields(page.owner, f)
    size = 30
    advance = MONO_ADVANCE * size
    # "SB RV - RS NX - 36": the fields with the separators of the compact code.
    layout: list[tuple[str, Optional[int]]] = []
    for i, (code, _, _) in enumerate(fields):
        if i in (2, 4):
            layout.append(("-", None))
        layout.append((code, i))
    x = MARGIN + 20
    top = y + 34
    centers: dict[int, float] = {}
    for token, index in layout:
        width = len(token) * advance
        c.text(x, top, token, size=size, mono=True, bold=index is not None,
               role="ink" if index is not None else "muted")
        if index is not None:
            centers[index] = x + width / 2
        x += width + advance
    label_x = x + 40
    drop0 = top + 18
    step = 26
    n = len(fields)
    for i, (code, name, meaning) in enumerate(fields):
        cx = centers[i]
        ly = drop0 + (n - i) * step
        c.line(cx, top + 8, cx, ly, width=1)
        c.line(cx, ly, label_x - 6, ly, width=1)
        c.circle(cx, top + 8, 1.8, width=0, fill="ink")
        c.text(label_x, ly + 4, name, size=12, bold=True)
        c.text(label_x + 128, ly + 4, meaning, size=12, role="muted")
    y = drop0 + n * step + 40

    c.text(MARGIN, y, "Table 8-1. Orderable Device", size=11, bold=True)
    y += 8
    pins = len(pin_repos(f, src.repos))
    rows = [[ordering_code(page.owner, f), f"SOIC ({pins})", str(pins), "ACTIVE",
             f"{src.as_of:%Y-%m-%d}"]]
    columns = [Column("ORDERABLE PART NUMBER", 230, mono=True), Column("PACKAGE", 150),
               Column("PINS", 90, "end"), Column("STATUS", 150, "middle"),
               Column("REVISION", 188, "end", mono=True)]
    y = draw_table(c, MARGIN, y, columns, rows) + 36

    half = (CONTENT - 24) / 2
    c.text(MARGIN, y, "Table 8-2. Domain Codes", size=11, bold=True)
    c.text(MARGIN + half + 24, y, "Table 8-3. Language Codes", size=11, bold=True)
    y += 8
    domain_rows = [[d.code, d.title, str(len(n))] for d, n in f.domains if n]
    lang_rows = [[language_code(lang), lang, str(count)] for lang, count in f.languages[:8]]
    cols_d = [Column("CODE", 70, mono=True), Column("DOMAIN", half - 150),
              Column("REPOS", 80, "end")]
    cols_l = [Column("CODE", 70, mono=True), Column("LANGUAGE", half - 150),
              Column("REPOS", 80, "end")]
    end_d = draw_table(c, MARGIN, y, cols_d, domain_rows)
    end_l = draw_table(c, MARGIN + half + 24, y, cols_l, lang_rows)
    y = max(end_d, end_l) + 20
    if len(f.languages) > len(lang_rows):
        rest = len(f.languages) - len(lang_rows)
        c.text(MARGIN + half + 24, y, f"{rest} more languages with fewer repositories.",
               size=10, role="muted")
    c.text(MARGIN, y, "Ties are broken by commits in the window.", size=10, role="muted")
    return page.footer(y + 26)


RENDERERS = {
    "cover": render_cover,
    "blocks": render_blocks,
    "timing": render_timing,
    "ratings": render_ratings,
    "ordering": render_ordering,
}
TITLES = {
    "cover": "Datasheet cover: pin configuration and electrical characteristics",
    "blocks": "Functional block diagram",
    "timing": "Timing diagram of monthly commit activity",
    "ratings": "Absolute maximum ratings",
    "ordering": "Ordering information",
}


def render_page(name: str, source: Source, theme: Theme,
                figures: Optional[Figures] = None) -> str:
    figures = figures or compute_figures(source)
    canvas = Canvas(theme)
    page = Page(source.owner, figures, source, PAGES.index(name) + 1, canvas)
    height = RENDERERS[name](page)
    title = f"{part_number(source.owner, figures)} — {TITLES[name]}"
    return document(theme, height, title, canvas.parts)


def render_all(source: Source) -> dict[str, str]:
    """Return {file name: SVG text} for every page in every theme."""
    figures = compute_figures(source)
    out: dict[str, str] = {}
    for name in PAGES:
        for theme in THEMES:
            suffix = "" if theme is LIGHT else "-dark"
            out[f"{name}{suffix}.svg"] = render_page(name, source, theme, figures)
    return out


# --------------------------------------------------------------------------- #
# Network layer
# --------------------------------------------------------------------------- #


def _get_json(url: str, token: Optional[str] = None):
    request = urllib.request.Request(url)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", USER_AGENT)
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _search_url(kind: str, query: str, page: int, per_page: int) -> str:
    params = urllib.parse.urlencode({"q": query, "per_page": per_page, "page": page})
    return f"{API_ROOT}/search/{kind}?{params}"


def fetch_repositories(owner: str, token: Optional[str] = None) -> list[dict]:
    """All public repositories owned by ``owner`` (search excludes forks)."""
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        payload = _get_json(_search_url("repositories", f"user:{owner} is:public",
                                        page, PER_PAGE), token)
        if payload.get("incomplete_results"):
            raise ValueError("repository search returned incomplete results")
        batch = payload.get("items") or []
        items.extend(batch)
        if len(batch) < PER_PAGE or len(items) >= payload.get("total_count", 0):
            break
    return items


def fetch_open_count(owner: str, kind: str, token: Optional[str] = None) -> int:
    """Open issues (``kind="issue"``) or pull requests (``"pr"``) across public repos."""
    payload = _get_json(
        _search_url("issues", f"user:{owner} is:public is:open is:{kind}", 1, 1), token
    )
    if payload.get("incomplete_results"):
        raise ValueError(f"{kind} search returned incomplete results")
    return int(payload.get("total_count", 0))


def fetch_git_log(owner: str, repo: Repo, workdir: Path) -> str:
    """Clone the default branch's commits only and return its ``git log``.

    An empty repository clones without error and has no commits, so it yields
    an empty log rather than a failure.
    """
    dest = workdir / f"{repo.name}.git"
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    subprocess.run(
        ["git", "clone", "--quiet", "--bare", "--filter=tree:0", "--single-branch",
         f"{GIT_ROOT}/{owner}/{repo.name}.git", str(dest)],
        check=True, env=env, timeout=600, capture_output=True,
    )
    head = subprocess.run(["git", "-C", str(dest), "rev-parse", "--verify", "--quiet", "HEAD"],
                          env=env, timeout=60, capture_output=True)
    if head.returncode != 0:
        return ""
    result = subprocess.run(
        ["git", "-C", str(dest), "log", "--format=%cI%x09%an%x09%ae"],
        check=True, env=env, timeout=120, capture_output=True, text=True,
    )
    return result.stdout


def fetch_activity(owner: str, repos: Sequence[Repo]) -> dict[str, Activity]:
    """Read every repository's history. A repository that cannot be read stops
    the build: drawing it as "no activity" would put a false figure on the page."""
    activity: dict[str, Activity] = {}
    with tempfile.TemporaryDirectory(prefix="datasheet-") as tmp:
        for repo in repos:
            try:
                log = fetch_git_log(owner, repo, Path(tmp))
            except (subprocess.SubprocessError, OSError) as exc:
                raise RuntimeError(f"could not read history of {repo.name}: {exc}") from exc
            activity[repo.name] = summarize_commits(parse_git_log(log))
    return activity


def collect(owner: str, tagline: str, token: Optional[str] = None,
            now: Optional[datetime] = None) -> Source:
    repos = tuple(parse_repositories(fetch_repositories(owner, token)))
    return Source(
        owner=owner,
        tagline=tagline,
        as_of=now or datetime.now(timezone.utc),
        repos=repos,
        activity=fetch_activity(owner, repos),
        open_issues=fetch_open_count(owner, "issue", token),
        open_prs=fetch_open_count(owner, "pr", token),
    )


def write_pages(pages: Mapping[str, str], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in pages.items():
        (out_dir / name).write_text(text, encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("owner", help="GitHub account to draw")
    parser.add_argument("--out", type=Path, default=Path("docs/datasheet"),
                        help="output directory (default: docs/datasheet)")
    parser.add_argument("--tagline", default="", help="one line under the part number")
    parser.add_argument("--readme", type=Path,
                        help="also write the register map between the REGMAP "
                             "markers of this README")
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"),
                        help="GitHub token (default: $GITHUB_TOKEN)")
    args = parser.parse_args(argv)
    try:
        source = collect(args.owner, args.tagline, token=args.token)
    except (urllib.error.URLError, ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    figures = compute_figures(source)
    section = None
    if args.readme:
        import regmap  # imported here: regmap itself imports this module

        try:
            readme = args.readme.read_text(encoding="utf-8")
            section = regmap.replace_section(readme, regmap.render_regmap(source, figures))
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    write_pages(render_all(source), args.out)
    print(f"wrote {len(PAGES) * len(THEMES)} pages for {len(source.repos)} repositories "
          f"to {args.out}")
    if section is not None:
        args.readme.write_text(section, encoding="utf-8")
        print(f"wrote the register map to {args.readme}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
