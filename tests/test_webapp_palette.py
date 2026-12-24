"""ODL-1076 follow-up: the Webapp skin paints BRAND.md's core palette, not v0.

The tenant's Webapp surface — the workspace route and the ODL-1076 chat-only
first route — must paint the sheet's core tokens: --paper #EADFC4,
--card #F2E9D4, --panel #DDD0AE, --ink #1C1813, --soft #4A4136,
--error #6E2A2A and --edge rgba(28,24,19,.55). The retired v0 paper
(#F6F0E4 / #FBF6EA / #8F3418 / #CFC9BE, BRAND.md §Legacy surfaces) belongs to
the demo template only and must not appear in the skin, the brand script, the
image copies or the installer's embedded bytes.

These tests read the shipped values, re-measure the contrast pairs the sheet
states, and drive the installer's and the image helper's own splice over a
vendor shell carrying the vendor's `<meta name="theme-color" content="#0a0a0a">`.
"""

from __future__ import annotations

import importlib.util
import hashlib
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SKIN = ROOT / "templates" / "skin.yaml"
BRAND_JS = ROOT / "templates" / "webapp-brand.js"
IMAGE = ROOT / "deploy" / "image"
IMAGE_BRAND_JS = IMAGE / "webapp-brand.js"
HELPER = IMAGE / "odile-webapp-brand.py"
INSTALLER = ROOT / "installer" / "odile_install.py"
RELEASE_INSTALLER = ROOT / "release" / "odile_install.py"
RECIPES_SKILL = ROOT / "skills" / "odile-recipes" / "SKILL.md"
CHROME_CSS = IMAGE / "webapp-chrome.css"
DEMO_HOST_CHROME_CSS = ROOT / "deploy" / "demo-host" / "webapp-chrome.css"

PAPER = "#EADFC4"
CARD = "#F2E9D4"
PANEL = "#DDD0AE"
INK = "#1C1813"
SOFT = "#4A4136"
ERROR = "#6E2A2A"
EDGE_HEX = "#797263"  # rgba(28,24,19,.55) composited on --paper
EDGE = "rgba(28,24,19,.55)"

V0 = ("#F6F0E4", "#FBF6EA", "#8F3418", "#CFC9BE")

VENDOR_SHELL = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "  <head>\n"
    '    <meta charset="UTF-8" />\n'
    '    <meta name="theme-color" content="#0a0a0a" />\n'
    "    <title>Hermes</title>\n"
    "  </head>\n"
    "  <body>\n"
    '    <div id="root"></div>\n'
    "  </body>\n"
    "</html>\n"
)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    value = hex_colour.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def contrast(foreground: str, background: str) -> float:
    def lum(colour: str) -> float:
        r, g, b = _rgb(colour)
        return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)
    a, b = lum(foreground), lum(background)
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


def composite(foreground: tuple[int, int, int], alpha: float, background: str) -> str:
    bg = _rgb(background)
    return "#%02X%02X%02X" % tuple(
        round(foreground[i] * alpha + bg[i] * (1 - alpha)) for i in range(3)
    )


def skin_colors(text: str) -> dict[str, str]:
    """The `colors:` block's string roles, in file order."""
    block = text.split("\ncolors:\n", 1)[1].split("\nbranding:", 1)[0]
    found: dict[str, str] = {}
    for line in block.splitlines():
        match = re.match(r"^\s+([a-z_]+):\s+\"([^\"]+)\"\s*$", line)
        if match:
            found[match.group(1)] = match.group(2)
    return found


class SkinPaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SKIN.read_text(encoding="utf-8")
        cls.colors = skin_colors(cls.text)

    def test_the_page_is_core_paper_not_v0(self) -> None:
        self.assertEqual(self.colors["background"], PAPER)
        for role in ("ui_text", "banner_text", "banner_title", "ui_accent",
                     "banner_accent", "prompt", "ui_tool", "session_label"):
            self.assertEqual(self.colors[role], INK, role)

    def test_secondary_and_success_roles_are_soft(self) -> None:
        for role in ("banner_dim", "ui_label", "ui_ok", "ui_warn",
                     "status_bar_dim", "status_bar_good", "status_bar_warn",
                     "shell_dollar", "ui_thinking", "diff_added",
                     "syntax_comment"):
            self.assertEqual(self.colors[role], SOFT, role)

    def test_the_error_roles_are_oxblood(self) -> None:
        for role in ("ui_error", "status_bar_bad", "status_bar_critical",
                     "diff_removed"):
            self.assertEqual(self.colors[role], ERROR, role)

    def test_surfaces_are_card_and_panel(self) -> None:
        for role in ("status_bar_bg", "completion_menu_bg", "voice_status_bg"):
            self.assertEqual(self.colors[role], CARD, role)
        for role in ("completion_menu_current_bg", "selection_bg"):
            self.assertEqual(self.colors[role], PANEL, role)

    def test_the_boundary_roles_are_the_edge_at_three_to_one(self) -> None:
        for role in ("ui_border", "banner_border", "input_rule",
                     "response_border", "session_border"):
            self.assertEqual(self.colors[role], EDGE_HEX, role)
            for surface in (PAPER, CARD, PANEL):
                self.assertGreaterEqual(contrast(self.colors[role], surface), 3.0,
                                        f"{role} on {surface}")

    def test_contrast_pairs_hold_at_the_sheet_numbers(self) -> None:
        pairs = {
            (INK, PAPER): 13.33,
            (SOFT, PAPER): 7.55,
            (ERROR, PAPER): 7.82,
            (INK, CARD): 14.61,
            (SOFT, CARD): 8.27,
            (ERROR, CARD): 8.57,
        }
        for (fg, bg), expected in pairs.items():
            self.assertAlmostEqual(contrast(fg, bg), expected, places=2,
                                   msg=f"{fg} on {bg}")
        edge = composite((28, 24, 19), 0.55, PAPER)
        self.assertEqual(edge, EDGE_HEX)
        self.assertAlmostEqual(contrast(edge, PAPER), 3.60, places=2)
        self.assertAlmostEqual(
            contrast(composite((28, 24, 19), 0.55, CARD), CARD), 3.73, places=2)

    def test_no_retired_v0_value_survives_in_the_skin(self) -> None:
        upper = self.text.upper()
        for legacy in V0:
            self.assertNotIn(legacy, upper)

    def test_custom_css_names_the_sheet_tokens_and_selection_pair(self) -> None:
        css = self.text.split("customCSS: |", 1)[1]
        for token, value in (
            ("--paper", PAPER), ("--card", CARD), ("--panel", PANEL),
            ("--ink", INK), ("--soft", SOFT), ("--error", ERROR),
            ("--edge", EDGE),
        ):
            self.assertIn(f"{token}: {value}", css)
        selection = re.search(r"::selection\s*\{([^}]*)\}", css)
        self.assertIsNotNone(selection)
        block = selection.group(1).lower()
        self.assertIn("background: #1c1813", block)
        self.assertIn("color: #eadfc4", block)

    def test_the_comments_name_the_sheet_tokens_not_v0(self) -> None:
        head = self.text.split("name: odile", 1)[0]
        self.assertIn("#EADFC4", head)
        self.assertIn("#6E2A2A", head)
        self.assertIn("rgba(28,24,19,.55)", head)
        self.assertNotIn("paper-v0", head)
        self.assertNotIn("F6F0E4", head)


class BrandScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.script = BRAND_JS.read_text(encoding="utf-8")

    def test_boot_background_and_early_guard_paint_core_paper(self) -> None:
        self.assertIn("localStorage.setItem('hermes-boot-background', '#EADFC4')",
                      self.script)
        self.assertIn("'--theme-background-seed:#EADFC4 !important;'", self.script)
        self.assertNotIn("#F6F0E4", self.script)

    def test_the_image_copy_is_the_template_byte_for_byte(self) -> None:
        self.assertEqual(IMAGE_BRAND_JS.read_bytes(), BRAND_JS.read_bytes())


class SkillPaletteTests(unittest.TestCase):
    """The tenant recipe skill paints the same core paper BRAND.md states."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.installer = load_module(INSTALLER, "odile_installer_skill_palette")

    def test_the_csv_recipe_paints_core_paper_not_v0(self) -> None:
        text = RECIPES_SKILL.read_text(encoding="utf-8")
        self.assertIn("background `#EADFC4`", text)
        upper = text.upper()
        for legacy in V0:
            self.assertNotIn(legacy, upper)

    def test_the_embedded_skill_is_the_source_and_names_no_v0_hex(self) -> None:
        source = RECIPES_SKILL.read_bytes()
        embedded = {name: (path, digest, text)
                    for name, path, digest, text in self.installer.TENANT_SKILLS}
        self.assertIn("odile-recipes", embedded)
        path, digest, text = embedded["odile-recipes"]
        self.assertEqual(path, "skills/odile-recipes/SKILL.md")
        self.assertEqual(digest, hashlib.sha256(source).hexdigest())
        self.assertEqual(text.encode("utf-8"), source)
        upper = text.upper()
        for legacy in V0:
            self.assertNotIn(legacy, upper)

    def test_the_release_installer_copy_is_the_signed_bytes(self) -> None:
        self.assertEqual(RELEASE_INSTALLER.read_bytes(), INSTALLER.read_bytes())


class ChromeStylesheetCommentTests(unittest.TestCase):
    """The shipped chrome CSS comments describe the skin's core tokens."""

    def test_the_two_copies_are_identical_and_name_no_v0_paper(self) -> None:
        image = CHROME_CSS.read_text(encoding="utf-8")
        self.assertEqual(DEMO_HOST_CHROME_CSS.read_text(encoding="utf-8"), image)
        upper = image.upper()
        for legacy in V0:
            self.assertNotIn(legacy, upper)
        self.assertNotIn("--paper-v0", image)
        self.assertIn("seeds --paper #EADFC4", image)
        self.assertIn("(#EADFC4 on #1C1813)", image)


class ThemeColorSpliceTests(unittest.TestCase):
    """The vendor shell's #0a0a0a chrome bar becomes paper on the tenant."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.installer = load_module(INSTALLER, "odile_installer_webapp_palette")
        cls.helper = load_module(HELPER, "odile_helper_webapp_palette")

    def test_with_brand_rewrites_the_vendor_theme_color(self) -> None:
        for module in (self.installer, self.helper):
            out = module.with_brand(VENDOR_SHELL, "abc123")
            self.assertIn('<meta name="theme-color" content="#EADFC4" />', out)
            self.assertNotIn('content="#0a0a0a"', out)
            self.assertEqual(module.with_brand(out, "abc123"), out,
                             "a second splice must change nothing")

    def test_helper_and_installer_splices_agree(self) -> None:
        self.assertEqual(self.helper.with_brand(VENDOR_SHELL, "abc123"),
                         self.installer.with_brand(VENDOR_SHELL, "abc123"))

    def test_a_shell_without_a_theme_color_meta_is_unchanged(self) -> None:
        shell = VENDOR_SHELL.replace(
            '    <meta name="theme-color" content="#0a0a0a" />\n', "")
        for module in (self.installer, self.helper):
            out = module.with_brand(shell, "abc123")
            self.assertNotIn("theme-color", out)
            self.assertEqual(module.strip_brand(out), shell)

    def test_the_embedded_skin_and_brand_bytes_are_the_new_palette(self) -> None:
        skin = self.installer.SKIN_YAML
        brand = self.installer.BRAND_JS
        self.assertIn('background: "#EADFC4"', skin)
        self.assertIn('ui_error: "#6E2A2A"', skin)
        self.assertNotIn("#F6F0E4", skin)
        self.assertNotIn("#8F3418", skin)
        self.assertIn("'#EADFC4'", brand)
        self.assertNotIn("#F6F0E4", brand)


if __name__ == "__main__":
    unittest.main()
