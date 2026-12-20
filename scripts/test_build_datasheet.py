#!/usr/bin/env python3
"""Unit tests for build_datasheet.py.

The GitHub API is mocked. The git layer runs real ``git`` against local
repositories created in a temporary directory, so no test touches the network.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import build_datasheet as ds

AS_OF = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
SVG = "{http://www.w3.org/2000/svg}"


def raw(name: str, **overrides) -> dict:
    base = {
        "name": name,
        "description": f"{name} description",
        "language": "Python",
        "topics": [],
        "created_at": "2026-07-20T00:00:00Z",
        "pushed_at": "2026-12-01T00:00:00Z",
        "stargazers_count": 0,
        "fork": False,
        "private": False,
    }
    base.update(overrides)
    return base


def stamp(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def source(repos: list[ds.Repo], activity: dict[str, list[str]],
           issues: int = 3, prs: int = 2) -> ds.Source:
    return ds.Source(
        owner="sabas0ba",
        tagline="mochimochi engineer",
        as_of=AS_OF,
        repos=tuple(repos),
        activity={n: ds.summarize_commits([stamp(t) for t in times])
                  for n, times in activity.items()},
        open_issues=issues,
        open_prs=prs,
    )


def sample_source() -> ds.Source:
    repos = ds.parse_repositories([
        raw("stone", language="Scala", topics=["compiler", "rv32i"]),
        raw("variscite", language="Veryl", topics=["fpga", "veryl"]),
        raw("case", topics=["3d-printing", "tang-primer-20k"]),
        raw("deco", language="Rust", topics=["editor"]),
        raw("tig", language="Rust"),
        raw("dotfiles", language="Shell", topics=["nix"]),
        raw("vrc_props", language="C#", topics=["vrchat"]),
        raw("notes", description="", stargazers_count=2),
    ])
    return source(repos, {
        "stone": ["2026-08-03T00:00:00", "2026-08-04T00:00:00", "2026-12-10T00:00:00"],
        "deco": ["2026-09-01T00:00:00", "2026-12-17T00:00:00"],
        "dotfiles": ["2026-07-30T00:00:00"],
        "tig": ["2026-09-02T00:00:00"],
        "variscite": [], "case": [], "vrc_props": [], "notes": [],
    })


class ParsingTest(unittest.TestCase):
    def test_drops_forks_and_private_repositories(self):
        repos = ds.parse_repositories([
            raw("b"), raw("fork", fork=True), raw("secret", private=True), raw("A"),
        ])
        self.assertEqual([r.name for r in repos], ["A", "b"])

    def test_git_log_skips_bots_and_malformed_lines(self):
        log = "\n".join([
            "2026-08-01T10:00:00+09:00\tsabas0ba\ts@example.com",
            "2026-08-02T10:00:00+00:00\tgithub-actions[bot]\t4189+github-actions[bot]@users.noreply.github.com",
            "2026-08-03T10:00:00+00:00\tdependabot\t49699333+dependabot[bot]@users.noreply.github.com",
            "not a log line",
        ])
        times = ds.parse_git_log(log)
        self.assertEqual(len(times), 1)

    def test_months_are_counted_in_utc(self):
        # 08:30 on Aug 1 in Tokyo is still July in UTC.
        times = ds.parse_git_log("2026-08-01T08:30:00+09:00\tme\tme@example.com")
        self.assertEqual(dict(ds.summarize_commits(times).monthly), {"2026-07": 1})


class WindowTest(unittest.TestCase):
    def test_full_window_crosses_a_year(self):
        months = ds.window_months(datetime(2026, 3, 5, tzinfo=timezone.utc))
        self.assertEqual(len(months), 12)
        self.assertEqual((months[0], months[-1]), ("2025-04", "2026-03"))

    def test_window_starts_at_first_commit(self):
        self.assertEqual(ds.window_months(AS_OF, "2026-10"),
                         ["2026-10", "2026-11", "2026-12"])

    def test_window_always_holds_the_current_month(self):
        self.assertEqual(ds.window_months(AS_OF, "2027-01"), ["2026-12"])


class ClassificationTest(unittest.TestCase):
    def classify(self, **fields) -> str:
        return ds.classify(ds.Repo(name="x", **fields)).code

    def test_topics_win_over_language(self):
        self.assertEqual(self.classify(language="Rust", topics=("vrchat",)), "VR")

    def test_order_settles_overlaps(self):
        self.assertEqual(self.classify(topics=("3d-printing", "fpga")), "CD")
        self.assertEqual(self.classify(topics=("compiler", "rv32i")), "CC")

    def test_rust_without_topics_is_a_rust_tool(self):
        self.assertEqual(self.classify(language="Rust"), "RS")

    def test_topics_match_case_insensitively(self):
        self.assertEqual(self.classify(topics=("FPGA",)), "RV")

    def test_everything_else_is_a_utility(self):
        self.assertEqual(self.classify(language="JavaScript", topics=("web",)), "UT")


class CodesTest(unittest.TestCase):
    def test_family_code(self):
        self.assertEqual(ds.family_code("sabas0ba"), "SB")
        self.assertEqual(ds.family_code("aeiou"), "AX")
        self.assertEqual(ds.family_code("0123"), "XX")

    def test_language_code_falls_back_to_letters(self):
        self.assertEqual(ds.language_code("Rust"), "RS")
        self.assertEqual(ds.language_code("Elixir"), "EL")
        self.assertEqual(ds.language_code("F"), "FX")


class FiguresTest(unittest.TestCase):
    def setUp(self):
        self.figures = ds.compute_figures(sample_source())

    def test_window_and_totals(self):
        f = self.figures
        self.assertEqual(f.months, ("2026-07", "2026-08", "2026-09", "2026-10",
                                    "2026-11", "2026-12"))
        self.assertEqual(f.month_totals, (1, 2, 2, 0, 0, 2))
        self.assertEqual(f.month_active, (1, 1, 2, 0, 0, 2))
        self.assertEqual(f.window_total, 7)
        self.assertEqual(f.active_repos, 4)

    def test_counts(self):
        f = self.figures
        self.assertEqual(f.count, 8)
        self.assertEqual(f.concurrent, 2)  # stone and deco within 30 days
        self.assertEqual(f.peak_single, (2, "stone", "2026-08"))
        self.assertEqual(f.no_description, 1)
        self.assertEqual(f.stars, 2)
        self.assertEqual((f.open_issues, f.open_prs), (3, 2))

    def test_language_ties_go_to_the_busier_language(self):
        # Python and Rust both have two repositories; Rust has more commits.
        self.assertEqual(self.figures.languages[0], ("Rust", 2))
        self.assertEqual(self.figures.languages[1], ("Python", 2))

    def test_domains_and_ordering_code(self):
        grouped = {d.code: names for d, names in self.figures.domains}
        self.assertEqual(grouped["RS"], ("deco", "tig"))
        self.assertEqual(grouped["NX"], ("dotfiles",))
        self.assertEqual(grouped["UT"], ("notes",))
        # Every block has one repository; Rust tools win on commits.
        self.assertEqual(self.figures.primary_domain.code, "RS")
        self.assertEqual(ds.ordering_code("sabas0ba", self.figures), "SBRS-RSNX-8")

    def test_pins_are_an_even_count_busiest_first(self):
        pins = ds.pin_repos(self.figures, sample_source().repos)
        self.assertEqual(len(pins), 8)
        self.assertEqual(pins[:2], ["stone", "deco"])

    def test_stats3_uses_the_median(self):
        self.assertEqual(ds.stats3([1, 2, 10]), ("1", "2", "10"))
        self.assertEqual(ds.stats3([1, 2]), ("1", "1.5", "2"))
        self.assertEqual(ds.stats3([]), ("–", "–", "–"))


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.pages = ds.render_all(sample_source())

    def test_every_page_in_both_themes(self):
        expected = {f"{p}{s}.svg" for p in ds.PAGES for s in ("", "-dark")}
        self.assertEqual(set(self.pages), expected)

    def test_pages_are_well_formed_and_sized(self):
        for name, text in self.pages.items():
            with self.subTest(page=name):
                root = ET.fromstring(text)
                self.assertEqual(root.get("width"), str(ds.WIDTH))
                self.assertGreater(float(root.get("height")), 200)

    def test_themes_use_their_own_paper(self):
        self.assertIn(ds.LIGHT.paper, self.pages["cover.svg"])
        self.assertNotIn(ds.DARK.paper, self.pages["cover.svg"])
        self.assertIn(ds.DARK.paper, self.pages["cover-dark.svg"])

    def test_no_gradients_filters_or_shadows(self):
        for text in self.pages.values():
            for tag in ("linearGradient", "radialGradient", "filter", "feDropShadow"):
                self.assertNotIn(f"<{tag}", text)

    def test_repository_names_keep_their_underscores(self):
        root = ET.fromstring(self.pages["timing.svg"])
        texts = ["".join(t.itertext()) for t in root.iter(f"{SVG}text")]
        self.assertIn("stone", texts)
        cover = ET.fromstring(self.pages["cover.svg"])
        labels = {"".join(t.itertext()): t for t in cover.iter(f"{SVG}text")}
        self.assertIn("vrc_props", labels)
        self.assertEqual(list(labels["vrc_props"]), [])  # no subscript tspan

    def test_symbols_get_subscripts(self):
        root = ET.fromstring(self.pages["ratings.svg"])
        subs = ["".join(t.itertext()) for t in root.iter(f"{SVG}tspan")]
        self.assertIn("OPEN", subs)

    def test_names_are_escaped(self):
        hostile = source([ds.Repo(name="<b>&x", description="")],
                         {"<b>&x": ["2026-12-01T00:00:00"]})
        for text in ds.render_all(hostile).values():
            ET.fromstring(text)
            self.assertNotIn("<b>&x", text)

    def test_repository_names_link_to_github(self):
        def links(page: str) -> dict[str, str]:
            root = ET.fromstring(self.pages[page])
            return {"".join(a.itertext()): a.get("href") for a in root.iter(f"{SVG}a")}

        owner = sample_source().owner
        for page in ("cover.svg", "blocks.svg", "timing.svg", "timing-dark.svg"):
            with self.subTest(page=page):
                self.assertEqual(links(page)["stone"], f"https://github.com/{owner}/stone")
        self.assertEqual(links("cover.svg")[f"github.com/{owner}"],
                         f"https://github.com/{owner}")

    def test_style_rules_are_scoped_to_the_page(self):
        for name, text in self.pages.items():
            with self.subTest(page=name):
                root = ET.fromstring(text)
                self.assertEqual(root.get("class"), ds.ROOT_CLASS)
                self.assertEqual(root.get("role"), "group")
                style = "".join(next(root.iter(f"{SVG}style")).itertext())
                for rule in style.split("}"):
                    if rule.strip():
                        self.assertTrue(rule.strip().startswith(f".{ds.ROOT_CLASS} "), rule)

    def test_link_targets_are_escaped(self):
        hostile = source([ds.Repo(name='a"b', description="")],
                         {'a"b': ["2026-12-01T00:00:00"]})
        root = ET.fromstring(ds.render_all(hostile)["timing.svg"])
        hrefs = [a.get("href") for a in root.iter(f"{SVG}a")]
        self.assertIn('https://github.com/sabas0ba/a"b', hrefs)

    def test_empty_account_still_renders(self):
        for text in ds.render_all(source([], {})).values():
            ET.fromstring(text)

    def test_wrap_names(self):
        lines = ds.wrap_names("Lead:", ["aaaa", "bbbb", "cccc"], 12)
        self.assertEqual(lines, ["Lead: aaaa,", "bbbb, cccc"])


class SearchTest(unittest.TestCase):
    def test_paginates_until_a_short_page(self):
        pages = [
            {"total_count": 150, "items": [raw(f"r{i}") for i in range(100)]},
            {"total_count": 150, "items": [raw(f"s{i}") for i in range(50)]},
        ]
        with mock.patch.object(ds, "_get_json", side_effect=pages) as get:
            items = ds.fetch_repositories("sabas0ba")
        self.assertEqual(len(items), 150)
        self.assertEqual(get.call_count, 2)
        self.assertIn("q=user%3Asabas0ba+is%3Apublic", get.call_args_list[0].args[0])

    def test_incomplete_results_are_an_error(self):
        with mock.patch.object(ds, "_get_json",
                               return_value={"incomplete_results": True, "items": []}):
            with self.assertRaises(ValueError):
                ds.fetch_repositories("sabas0ba")
            with self.assertRaises(ValueError):
                ds.fetch_open_count("sabas0ba", "pr")

    def test_open_count_query(self):
        with mock.patch.object(ds, "_get_json", return_value={"total_count": 7}) as get:
            self.assertEqual(ds.fetch_open_count("sabas0ba", "issue"), 7)
        self.assertIn("is%3Aopen+is%3Aissue", get.call_args.args[0])


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class GitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        owner = self.root / "remote" / "me"
        owner.mkdir(parents=True)
        self.git("init", "--quiet", "--bare", str(owner / "empty.git"))
        work = self.root / "work"
        self.git("init", "--quiet", "-b", "main", str(work))
        for who, mail, when in [("me", "me@example.com", "2026-08-01T00:00:00Z"),
                                ("bot[bot]", "1+bot[bot]@users.noreply.github.com",
                                 "2026-09-01T00:00:00Z")]:
            self.git("-C", str(work), "-c", f"user.name={who}", "-c", f"user.email={mail}",
                     "commit", "--quiet", "--allow-empty", "-m", "x",
                     env={"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when})
        self.git("clone", "--quiet", "--bare", str(work), str(owner / "full.git"))
        patcher = mock.patch.object(ds, "GIT_ROOT", (self.root / "remote").as_uri())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def git(self, *args, env=None):
        subprocess.run(["git", *args], check=True, env={**self.env, **(env or {})},
                       capture_output=True)

    def test_reads_history_without_bots(self):
        activity = ds.fetch_activity("me", [ds.Repo(name="full")])
        self.assertEqual(dict(activity["full"].monthly), {"2026-08": 1})

    def test_empty_repository_has_no_activity(self):
        activity = ds.fetch_activity("me", [ds.Repo(name="empty")])
        self.assertEqual(dict(activity["empty"].monthly), {})
        self.assertIsNone(activity["empty"].last_commit)

    def test_unreadable_repository_stops_the_build(self):
        with self.assertRaises(RuntimeError):
            ds.fetch_activity("me", [ds.Repo(name="missing")])


if __name__ == "__main__":
    unittest.main()
