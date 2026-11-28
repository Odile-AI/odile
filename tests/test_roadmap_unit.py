#!/usr/bin/python3
"""The roadmap unit generates the page from the HQ checkout, not the deployed tree.

`deploy/roadmap/odile-roadmap.service` is the committed source of truth that
`scripts/deploy.sh` installs. Until t_362824ce (`main` 5446227) the unit read
the deployed tree (`/opt/odile`), which only a deploy refreshes, while
`docs/backlog.yaml` is edited on HQ every pulse — so the "generated, so it
cannot drift" page served the last deploy's plan (measured 2026-11-24 to
2026-11-27: the page served 24 November while HQ held 27 November). Since that
fix, `WorkingDirectory=%h/odile`, the two `%h/odile` paths in `ExecStart` and
the `ExecStartPre` that rewrites the footer's source file every tick are the
whole property, and nothing else in the tree reads them:
`tests/test_deploy_hq_tools.py` only copies the unit into a fixture, so a
revert to `/opt/odile` — or a live unit installed from a working-tree edit no
card owned, which is what happened on 2026-11-27 — was invisible to `make
check`. This module is that fence.

`parse_unit` is the reader `tests/test_claim_worker.py` uses for the claim
worker's unit. That module is HQ-only (`.git/info/exclude`), so a card worktree
carries no copy to import; the function is repeated here, unchanged.

The old `/opt/odile` unit must fail these tests:

    tmp=$(mktemp -d)
    mkdir -p "$tmp/deploy/roadmap"
    cd ~/odile && git cat-file -p 0af934b > "$tmp/deploy/roadmap/odile-roadmap.service"
    install -D -m 0644 <this file> "$tmp/tests/test_roadmap_unit.py"
    cd "$tmp" && /usr/bin/python3 tests/test_roadmap_unit.py
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNIT = ROOT / "deploy" / "roadmap" / "odile-roadmap.service"

# `%h` expands to root's home because the unit sets `User=root`, so these are
# the live HQ checkout and the state file the unit's own pre-step refreshes.
HQ = "%h/odile"
SOURCE_FILE = "/var/lib/odile/roadmap-source"
PAGE = "/var/lib/odile/roadmap.html"


def parse_unit(path: Path) -> dict[str, dict[str, list[str]]]:
    """A systemd unit as {section: {key: [values]}}.

    systemd repeats a key rather than making a list, so values are kept in
    order; `#` and `;` start a comment line and blank lines are skipped.
    """
    data: dict[str, dict[str, list[str]]] = {}
    section: str | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            data.setdefault(section, {})
            continue
        key, _, value = line.partition("=")
        if section is None:
            raise AssertionError(f"{path}: {raw!r} is outside a section")
        data[section].setdefault(key.strip(), []).append(value.strip())
    return data


def one(unit: dict[str, dict[str, list[str]]], section: str, key: str) -> str:
    values = unit.get(section, {}).get(key, [])
    if len(values) != 1:
        raise AssertionError(f"[{section}] {key} has {len(values)} values: {values}")
    return values[0]


def git_env() -> dict[str, str]:
    """The environment a fixture git repo needs: no inherited `GIT_*`.

    `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_NOSYSTEM` are kept on purpose — they
    are how the fixtures make git reads hermetic on a host whose `$HOME/.gitconfig`
    sets `commit.gpgsign` or a `core.hooksPath`.
    """
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "Roadmap Unit"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "roadmap-unit@odile.fyi"
    return env


def option(argv: list[str], name: str) -> str:
    """The value after `name`, failing when the flag is absent."""
    if name not in argv:
        raise AssertionError(f"{name} is not in {argv}")
    return argv[argv.index(name) + 1]


class RoadmapUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.unit = parse_unit(UNIT)

    def service(self, key: str) -> str:
        return one(self.unit, "Service", key)

    def test_type_and_user(self) -> None:
        # A oneshot because the timer owns the schedule; root because the board
        # database is under /root/.hermes and the page under /var/lib/odile.
        self.assertEqual(self.service("Type"), "oneshot")
        self.assertEqual(self.service("User"), "root")

    def test_working_directory_is_the_hq_checkout(self) -> None:
        self.assertEqual(self.service("WorkingDirectory"), HQ)

    def test_exec_start_runs_the_hq_generator_on_the_hq_backlog(self) -> None:
        argv = shlex.split(self.service("ExecStart"))
        self.assertEqual(argv[0], "/usr/bin/python3")
        self.assertEqual(argv[1], f"{HQ}/tools/roadmap_page.py")
        self.assertEqual(option(argv, "--backlog"), f"{HQ}/docs/backlog.yaml")
        self.assertEqual(option(argv, "--out"), PAGE)
        self.assertEqual(option(argv, "--source-file"), SOURCE_FILE)

    def test_exec_start_pre_refreshes_the_footer_source_file(self) -> None:
        pre = shlex.split(self.service("ExecStartPre"))
        self.assertEqual(pre[:2], ["/bin/sh", "-c"])
        body = pre[2]
        self.assertRegex(body, r"git\s+-C\s+%h/odile\s+rev-parse\s+--short\s+HEAD")
        self.assertRegex(body, r">\s*" + re.escape(SOURCE_FILE) + r"(?:\s|$)")
        self.assertNotIn("/opt/odile", body)

    def test_the_pre_step_writes_the_checkout_head(self) -> None:
        """The pre-step is a command, not a sentence: run it against a fixture.

        `%h` and the source-file path are lifted to a temp home so nothing
        writes /var/lib/odile; the rest of the shell body is the committed one.
        """
        with tempfile.TemporaryDirectory(prefix="roadmap-unit-") as tmp:
            home = Path(tmp) / "home"
            checkout = home / "odile"
            checkout.mkdir(parents=True)
            env = git_env()
            for command in (
                ["git", "init", "-q", "-b", "main"],
                ["git", "add", "README"],
                ["git", "commit", "-q", "-m", "fixture"],
            ):
                if command[1] == "add":
                    (checkout / "README").write_text("fixture\n", encoding="utf-8")
                subprocess.run(command, cwd=checkout, check=True, env=env, capture_output=True)
            head = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=checkout,
                check=True,
                env=env,
                capture_output=True,
                text=True,
            ).stdout.strip()

            out = Path(tmp) / "roadmap-source"
            body = shlex.split(self.service("ExecStartPre"))[2]
            body = body.replace("%h", str(home)).replace(SOURCE_FILE, str(out))
            result = subprocess.run(["/bin/sh", "-c", body], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(out.read_text(encoding="utf-8").strip(), head)

    def test_no_key_reads_the_deployed_tree(self) -> None:
        for section, keys in self.unit.items():
            for key, values in keys.items():
                for value in values:
                    self.assertNotIn("/opt/odile", value, f"[{section}] {key}")


if __name__ == "__main__":
    unittest.main()
