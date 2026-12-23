#!/usr/bin/env python3
"""Unit tests for regmap.py. No test touches the network."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_datasheet as ds
import regmap
from test_build_datasheet import raw, sample_source, source


def field_rows(markdown: str, register: str) -> list[str]:
    """The table rows inside the <details> block of one register."""
    head = re.search(rf"<summary><code>0x[0-9A-F]{{3}} {register}</code>", markdown)
    assert head, register
    body = markdown[head.end():markdown.index("</details>", head.end())]
    return [line for line in body.splitlines() if line.startswith("| `[")]


class StatusTest(unittest.TestCase):
    def test_fields_pack_msb_first(self):
        figures = ds.compute_figures(sample_source())
        self.assertEqual(regmap.status_values(figures), (8, 2, 3, 2))
        self.assertEqual(regmap.status_value(figures), 0x08020302)

    def test_counts_saturate_at_one_byte(self):
        figures = dataclasses.replace(ds.compute_figures(sample_source()),
                                      open_issues=300, open_prs=-1)
        self.assertEqual(regmap.status_values(figures)[2:], (0xFF, 0))

    def test_hex32_groups_digits(self):
        self.assertEqual(regmap.hex32(0x40000000), "0x4000_0000")
        self.assertEqual(regmap.hex32(5), "0x0000_0005")

    def test_bit_diagram_lines_line_up(self):
        lines = regmap.bit_diagram(ds.compute_figures(sample_source())).splitlines()
        widths = {len(line) for i, line in enumerate(lines) if i != 1}
        self.assertEqual(len(widths), 1, lines)
        self.assertLessEqual(len(lines[1]), widths.pop())
        top = lines[2]
        # Every bit number sits inside the byte cell it labels.
        for byte, (high, low) in enumerate(((31, 24), (23, 16), (15, 8), (7, 0))):
            left = 1 + byte * (regmap.CELL + 1)
            cell = lines[1][left:left + regmap.CELL]
            self.assertEqual(cell.split(), [str(high), str(low)])
            self.assertEqual(top[left - 1], "┌" if byte == 0 else "┬")
        self.assertIn("8 (0x08)", lines[4])
        self.assertTrue(lines[0].endswith("= 0x0802_0302"))


class RegistersTest(unittest.TestCase):
    def setUp(self):
        self.src = sample_source()
        self.figures = ds.compute_figures(self.src)
        self.registers = regmap.build_registers(self.src, self.figures)

    def test_one_register_per_non_empty_domain_in_order(self):
        self.assertEqual([r.name for r in self.registers],
                         ["VR", "CD", "CC", "RV", "NX", "RS", "UT"])
        self.assertEqual([r.offset for r in self.registers],
                         [4, 8, 12, 16, 20, 24, 28])

    def test_fields_follow_the_domain_order_from_bit_zero(self):
        rust = next(r for r in self.registers if r.name == "RS")
        self.assertEqual([(f.bit, f.repo.name) for f in rust.fields],
                         [(0, "deco"), (1, "tig")])

    def test_field_reads_one_only_with_a_recent_commit(self):
        rust = next(r for r in self.registers if r.name == "RS")
        self.assertEqual([f.running for f in rust.fields], [True, False])
        self.assertEqual(rust.value, 0b01)

    def test_access_follows_commits_in_the_window(self):
        by_name = {f.repo.name: f for r in self.registers for f in r.fields}
        self.assertTrue(by_name["tig"].writable)
        self.assertFalse(by_name["variscite"].writable)

    def test_a_domain_over_32_repositories_continues_in_a_second_register(self):
        repos = ds.parse_repositories([raw(f"tool{i:02d}") for i in range(35)])
        src = source(repos, {r.name: [] for r in repos})
        registers = regmap.build_registers(src, ds.compute_figures(src))
        self.assertEqual([(r.name, len(r.fields)) for r in registers],
                         [("UT", 32), ("UT_1", 3)])
        self.assertEqual([f.bit for f in registers[1].fields], [0, 1, 2])


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.markdown = regmap.render_regmap(sample_source())

    def test_register_table_lists_status_then_domains(self):
        rows = [line for line in self.markdown.splitlines() if line.startswith("| `0x")]
        self.assertEqual([row.split("|")[2].strip() for row in rows],
                         ["`STATUS`", "`VR`", "`CD`", "`CC`", "`RV`", "`NX`", "`RS`", "`UT`"])
        self.assertIn("| `0x018` | `RS` | `0x0000_0001` | Tools written in Rust |",
                      self.markdown)

    def test_repository_names_link_to_github(self):
        rows = field_rows(self.markdown, "RS")
        self.assertEqual(rows[0],
                         "| `[0]` | [deco](https://github.com/sabas0ba/deco) | RW | 1 | "
                         "deco description |")
        self.assertIn("| RW | 0 |", rows[1])

    def test_idle_repository_is_read_only(self):
        rows = field_rows(self.markdown, "RV")
        self.assertIn("[variscite](https://github.com/sabas0ba/variscite) | RO | 0 |", rows[0])

    def test_missing_description_reads_as_dash(self):
        self.assertTrue(field_rows(self.markdown, "UT")[0].endswith("| – |"))

    def test_free_text_cannot_break_the_table(self):
        repos = ds.parse_repositories([
            raw("odd_name", description="a | b <img src=x> `c`\nd [e](f) *g*"),
        ])
        markdown = regmap.render_regmap(source(repos, {"odd_name": []}))
        row = field_rows(markdown, "UT")[0]
        self.assertIn("[odd\\_name](https://github.com/sabas0ba/odd_name)", row)
        self.assertIn("a \\| b \\<img src=x\\> \\`c\\` d \\[e\\](f) \\*g\\*", row)
        self.assertEqual(row.count(" | "), 4)  # five cells, no extra column

    def test_header_names_the_part_and_date(self):
        self.assertIn("<sub>SBRS-RSNX-8 · base <code>0x4000_0000</code> · "
                      "as of 2026-12-18</sub>", self.markdown)

    def test_details_blocks_are_balanced_and_counted(self):
        self.assertEqual(self.markdown.count("<details>"), 7)
        self.assertEqual(self.markdown.count("</details>"), 7)
        self.assertIn("<summary><code>0x018 RS</code> · Rust tools · 2 fields</summary>",
                      self.markdown)
        self.assertIn("<summary><code>0x00C CC</code> · Compiler / Build · 1 field</summary>",
                      self.markdown)

    def test_legend_states_the_window(self):
        self.assertIn("in the last 30 days. RW fields had a commit in the last 6 months",
                      self.markdown)


class ReplaceSectionTest(unittest.TestCase):
    def test_replaces_between_markers_and_is_idempotent(self):
        readme = f"head\n{regmap.START}\nold\n{regmap.END}\ntail\n"
        once = regmap.replace_section(readme, "new")
        self.assertEqual(once, f"head\n{regmap.START}\nnew\n{regmap.END}\ntail\n")
        self.assertEqual(regmap.replace_section(once, "new"), once)

    def test_missing_markers_raise(self):
        with self.assertRaises(ValueError):
            regmap.replace_section("no markers", "x")
        with self.assertRaises(ValueError):
            regmap.replace_section(f"{regmap.END}\n{regmap.START}", "x")


class MainTest(unittest.TestCase):
    def run_main(self, readme_text: str) -> tuple[int, Path]:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        readme = tmp / "README.md"
        readme.write_text(readme_text, encoding="utf-8")
        with mock.patch.object(ds, "collect", return_value=sample_source()), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = ds.main(["sabas0ba", "--out", str(tmp / "out"), "--readme", str(readme)])
        return code, tmp

    def test_writes_pages_and_the_register_map(self):
        code, tmp = self.run_main(f"# hi\n{regmap.START}\n{regmap.END}\nrest\n")
        self.assertEqual(code, 0)
        text = (tmp / "README.md").read_text(encoding="utf-8")
        self.assertIn("### Register map", text)
        self.assertTrue(text.startswith("# hi\n") and text.endswith("rest\n"))
        self.assertEqual(len(list((tmp / "out").glob("*.svg"))), 10)

    def test_missing_markers_fail_before_writing_anything(self):
        code, tmp = self.run_main("# no markers\n")
        self.assertEqual(code, 1)
        self.assertEqual((tmp / "README.md").read_text(encoding="utf-8"), "# no markers\n")
        self.assertFalse((tmp / "out").exists())


if __name__ == "__main__":
    unittest.main()
