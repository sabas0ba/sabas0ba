"""Render the account as the register map of a peripheral, in GitHub Markdown.

The profile README cannot embed SVG markup: GitHub strips it, and an SVG shown
through ``<img>`` has neither selectable text nor working links. The register
map is therefore written in plain Markdown (tables, a code block and
``<details>``), which GitHub renders as text, in the reader's own light or dark
theme, with every repository name a link.

Layout of the section:

- ``STATUS`` at offset 0: four 8-bit fields (repositories, repositories with a
  recent commit, open issues, open pull requests), drawn as a bit diagram in a
  code block. A count above 255 reads as 0xFF.
- one register per domain that has repositories, in ``DOMAINS`` order. Each
  field is one repository, busiest first, starting at bit 0. A field reads 1
  when its repository had a commit in the last ``CONCURRENT_DAYS`` days. It is
  RW when the repository had a commit inside the observation window and RO
  when it had none. A domain with more than 32 repositories continues in a
  second register named ``<CODE>_1``, and so on.

The figures come from ``build_datasheet``; this module only lays them out and
has no network access.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional, Sequence

import build_datasheet as ds

START = "<!-- REGMAP:START -->"
END = "<!-- REGMAP:END -->"
BASE = 0x4000_0000
STRIDE = 4  # bytes between registers
WIDTH = 32  # bits per register
STATUS_FIELDS = ("REPOS", "RUNNING", "ISSUES", "PRS")  # MSB first, 8 bits each
CELL = 13  # characters inside one byte cell of the bit diagram


@dataclass(frozen=True)
class Field:
    bit: int
    repo: ds.Repo
    running: bool  # commit in the last CONCURRENT_DAYS days: the field reads 1
    writable: bool  # commit inside the observation window: RW, else RO


@dataclass(frozen=True)
class Register:
    offset: int
    name: str
    domain: ds.Domain
    fields: tuple[Field, ...]

    @property
    def value(self) -> int:
        return sum(1 << f.bit for f in self.fields if f.running)


def hex32(value: int) -> str:
    """0x4000_0000 style: eight digits split into two groups of four."""
    digits = f"{value & 0xFFFF_FFFF:08X}"
    return f"0x{digits[:4]}_{digits[4:]}"


def status_values(figures: ds.Figures) -> tuple[int, ...]:
    """REPOS, RUNNING, ISSUES, PRS, each saturated to one byte."""
    raw = (figures.count, figures.concurrent, figures.open_issues, figures.open_prs)
    return tuple(min(max(v, 0), 0xFF) for v in raw)


def status_value(figures: ds.Figures) -> int:
    value = 0
    for byte in status_values(figures):
        value = (value << 8) | byte
    return value


def build_registers(source: ds.Source, figures: ds.Figures) -> list[Register]:
    """One register per non-empty domain, after STATUS at offset 0."""
    repos = {r.name: r for r in source.repos}
    cutoff = source.as_of - timedelta(days=ds.CONCURRENT_DAYS)
    registers: list[Register] = []
    offset = STRIDE
    for domain, names in figures.domains:
        for index, start in enumerate(range(0, len(names), WIDTH)):
            chunk = names[start:start + WIDTH]
            fields = []
            for bit, name in enumerate(chunk):
                last = source.activity.get(name, ds.Activity()).last_commit
                fields.append(Field(
                    bit=bit,
                    repo=repos[name],
                    running=last is not None and last >= cutoff,
                    writable=figures.window_commits.get(name, 0) > 0,
                ))
            name = domain.code if index == 0 else f"{domain.code}_{index}"
            registers.append(Register(offset, name, domain, tuple(fields)))
            offset += STRIDE
    return registers


def md_text(text: str) -> str:
    """Make free text safe inside a table cell: one line, no Markdown or HTML."""
    out = []
    for ch in " ".join(text.split()):
        if ch in "\\`*_[]<>|#~":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def bit_diagram(figures: ds.Figures) -> str:
    """The STATUS register as a box drawing, MSB on the left."""
    values = status_values(figures)
    title = f"STATUS @ {hex32(BASE)}"
    total = f"= {hex32(status_value(figures))}"
    width = 4 * (CELL + 1) + 1
    header = title + total.rjust(width - len(title))

    labels = []
    for byte in range(4):
        high, low = 31 - 8 * byte, 24 - 8 * byte
        labels.append(f"{high:<2d}" + " " * (CELL - 4) + f"{low:>2d}")
    numbers = " " + " ".join(labels)

    def row(cells: Sequence[str]) -> str:
        return "│" + "│".join(c.center(CELL) for c in cells) + "│"

    return "\n".join([
        header,
        numbers,
        "┌" + "┬".join("─" * CELL for _ in range(4)) + "┐",
        row(STATUS_FIELDS),
        row([f"{v} (0x{v:02X})" for v in values]),
        "└" + "┴".join("─" * CELL for _ in range(4)) + "┘",
    ])


def render_regmap(source: ds.Source, figures: Optional[ds.Figures] = None) -> str:
    """The Markdown that goes between the REGMAP markers."""
    figures = figures or ds.compute_figures(source)
    registers = build_registers(source, figures)
    owner = source.owner
    window = len(figures.months)
    lines = [
        "### Register map",
        "",
        f"<sub>{md_text(ds.ordering_code(owner, figures))} · base "
        f"<code>{hex32(BASE)}</code> · as of {source.as_of.date().isoformat()}</sub>",
        "",
        "```text",
        bit_diagram(figures),
        "```",
        "",
        "| Offset | Register | Value | Description |",
        "| --- | --- | --- | --- |",
        f"| `0x{0:03X}` | `STATUS` | `{hex32(status_value(figures))}` | "
        "Repositories, running repositories, open issues and pull requests |",
    ]
    for reg in registers:
        lines.append(
            f"| `0x{reg.offset:03X}` | `{reg.name}` | `{hex32(reg.value)}` | "
            f"{md_text(reg.domain.application)} |"
        )
    lines += [
        "",
        f"Each field is one repository. It reads 1 when the repository had a commit "
        f"in the last {ds.CONCURRENT_DAYS} days. RW fields had a commit in the last "
        f"{window} months, RO fields had none.",
    ]
    for reg in registers:
        noun = "field" if len(reg.fields) == 1 else "fields"
        lines += [
            "",
            "<details>",
            f"<summary><code>0x{reg.offset:03X} {reg.name}</code> · "
            f"{md_text(reg.domain.title)} · {len(reg.fields)} {noun}</summary>",
            "",
            "| Bits | Field | Access | Value | Description |",
            "| --- | --- | --- | --- | --- |",
        ]
        for f in reg.fields:
            link = f"[{md_text(f.repo.name)}]({ds.repo_url(owner, f.repo.name)})"
            access = "RW" if f.writable else "RO"
            lines.append(
                f"| `[{f.bit}]` | {link} | {access} | {int(f.running)} | "
                f"{md_text(f.repo.description) or '–'} |"
            )
        lines += ["", "</details>"]
    return "\n".join(lines)


def replace_section(readme: str, section: str) -> str:
    """Put ``section`` between the REGMAP markers, keeping the markers."""
    start = readme.find(START)
    end = readme.find(END)
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"README markers not found or malformed: expected "
                         f"'{START}' ... '{END}'")
    return f"{readme[:start + len(START)]}\n{section}\n{readme[end:]}"
