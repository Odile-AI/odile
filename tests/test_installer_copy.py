"""The installer's copy of the tenant's config, its units and its boot path.

``installer/odile_install.py`` names this file for the backup-unit parity test:
the installer and ``scripts/backup.py`` render the same two units, and a drift
between them is a tenant whose backup unit differs from the one the program
writes. It also holds the behaviours the live tenant's 400 paid for
(t_d95b8c13):

* the tenant config names the machine's public host in the `webapp` block the
  Webapp listener reads (`webapp.public_url` sets its `listener_public_url`)
  and in the `dashboard` block — which is not the Webapp's fallback: measured
  2026-11-15 on the pinned Hermes, `dashboard.public_url` alone answers 400
  `Invalid Host header`;
* a failed optional oneshot (``odile-access-report``) does not abort the run
  before the agent restart that makes a rewritten config live;
* the boot-time release setup passes the recovery confirmation and the
  machine's public URL, so a converged install ends ``=== rc=0`` and keeps the
  host the owner declared.

The installer is a program, not a library, so each suite loads it the way the
other suites do: register the module in ``sys.modules`` before ``exec_module``
or the frozen dataclasses fail to resolve their annotations.

The second half is ODL-218 follow-up's guest export program: the installer
carries `odilectl/offboard.py`'s `EXPORT_PROGRAM` byte for byte and places
it at `/usr/local/bin/odile-export`, so a fresh tenant has the command the
drill placed by hand.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from odilectl import offboard  # noqa: E402  (the program's one owner)

INSTALLER = ROOT / "installer" / "odile_install.py"
GENERATOR = ROOT / "installer" / "embed_export.py"
BACKUP = ROOT / "scripts" / "backup.py"
SETUP = ROOT / "deploy" / "image" / "odile-release-setup.sh"
MEASUREMENT = "ab" * 48


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def tenant_layout_for(module, root: Path, public_url: str = "https://odl-test.odile.fyi"):
    return module.Layout.scratch(root=root, user="tenant", webapp_port=9130,
                                 public_url=public_url)


def old_model_block(model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1214") -> list[str]:
    """The pre-E1 model block: plain `custom` provider at NEAR AI's endpoint."""
    return [
        "model:",
        f'  default: "{model}"',
        '  provider: "custom"',
        '  base_url: "https://cloud-api.near.ai/v1"',
    ]


def old_custom_providers_block(model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1214") -> list[str]:
    """The pre-E1 plaintext route the installer wrote (ODL-1084 retires it)."""
    return [
        "custom_providers:",
        "  - name: Near AI",
        "    base_url: https://cloud-api.near.ai/v1",
        "    key_env: HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY",
        f"    model: {model}",
    ]


def settings_of(module, block: list[str]) -> list[str]:
    """The block's setting lines, flattened past their indentation."""
    return [module.setting_line(line).strip() for line in module.settings(block)]


class TempRoot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="odile-installer-copy-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class BackupUnitParityTest(TempRoot):
    """The installer's templates and scripts/backup.py must render one unit."""

    def test_the_backup_service_and_timer_are_byte_identical(self) -> None:
        installer = load_module(INSTALLER, "odile_install_copy_parity")
        backup = load_module(BACKUP, "odile_backup_copy_parity")
        values = dict(
            script=Path("/usr/local/lib/odile/backup.py"),
            repo_file=Path("/etc/odile/backup-repo.txt"),
            repo_arg="",
            key_file=Path("/etc/odile/repo-key"),
            recovery=Path("/etc/odile/recovery.txt"),
            home=Path("/home/tenant"),
            key=Path("/home/tenant/.ssh/id_ed25519"),
            known_hosts=Path("/home/tenant/.ssh/known_hosts"),
            status=Path("/var/lib/odile/backup-status.json"),
            slug="odl-test",
            url="https://odile.fyi/heartbeat",
            heartbeat_dir=Path("/home/tenant/.ssh"),
            host_arg="",
        )
        self.assertEqual(
            installer.BACKUP_SERVICE_TEMPLATE.format(**values),
            backup.SERVICE_TEMPLATE.format(**values))
        self.assertEqual(installer.BACKUP_TIMER_TEMPLATE, backup.TIMER_TEMPLATE)


class TenantConfigTrustedHostTest(TempRoot):
    """Both blocks name the host; the Webapp reads `webapp.public_url`."""

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_copy_config")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.seed = {"slug": "odl-test", "instance_id": "i-test",
                     "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214"}
        self.text = self.mod.render_tenant_config(self.layout, self.seed)
        self.preamble, self.blocks = self.mod.split_blocks(self.text)

    def test_the_config_declares_the_host_the_gateway_trusts(self) -> None:
        self.assertIn("dashboard", self.blocks,
                      "the tenant config carries no dashboard block")
        self.assertIn("public_url: https://odl-test.odile.fyi",
                      settings_of(self.mod, self.blocks["dashboard"]))

    def test_the_webapp_listener_declares_the_same_host(self) -> None:
        self.assertIn("public_url: https://odl-test.odile.fyi",
                      settings_of(self.mod, self.blocks["webapp"]))

    def test_dashboard_is_a_managed_block(self) -> None:
        self.assertIn("dashboard", self.mod.MANAGED_KEYS)

    def test_a_seed_without_a_model_renders_the_shipped_default(self) -> None:
        text = self.mod.render_tenant_config(
            self.layout, {"slug": "odl-test", "instance_id": "i-test"})
        self.assertIn('  default: "deepseek-ai/DeepSeek-V4.1-Flash-1214"\n', text)
        self.assertIn('  provider: "near-e2ee"\n', text)
        self.assertIn('    model: "Qwen/Qwen3-VL-30B-A3B-Instruct"\n', text)
        self.assertNotIn("custom_providers", text)

    def old_five_block(self, keys: tuple[str, ...] = ("model", "agent", "webapp", "onboarding")) -> str:
        lines = [*self.preamble, "_config_version: 52"]
        for key in keys:
            if key == "model":
                lines += old_model_block()
            elif key == "custom_providers":
                lines += old_custom_providers_block()
            else:
                lines += self.blocks[key]
        return "\n".join(lines)

    def test_a_five_block_tenant_gains_the_block_and_keeps_its_own(self) -> None:
        # The config this program wrote before this card: five managed blocks,
        # the display skin, and one key Hermes or the owner added.
        old = self.old_five_block(("model", "agent", "custom_providers", "webapp", "onboarding"))
        lines = old.splitlines()
        lines += ["", "display:", "  skin: odile", "telegram:", "  bot_token: owner-value", ""]
        old = "\n".join(lines)
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged, "the upgrade read as converged and wrote nothing")
        _, blocks = self.mod.split_blocks(merged)
        self.assertIn("public_url: https://odl-test.odile.fyi",
                      settings_of(self.mod, blocks["dashboard"]))
        self.assertIn("_config_version: 52", merged)
        self.assertIn("  bot_token: owner-value", merged)
        self.assertIn("display:\n  skin: odile", merged)
        self.assertNotIn("custom_providers", merged)
        self.assertIn("provider: near-e2ee", settings_of(self.mod, blocks["model"]))

    def test_an_owner_dashboard_block_keeps_its_keys(self) -> None:
        old = self.old_five_block(("model", "agent", "custom_providers", "webapp", "onboarding"))
        old += "\ndashboard:\n  basic_auth:\n    username: owner\n"
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged)
        _, blocks = self.mod.split_blocks(merged)
        self.assertIn("public_url: https://odl-test.odile.fyi",
                      settings_of(self.mod, blocks["dashboard"]))
        self.assertIn("  basic_auth:", merged)
        self.assertIn("    username: owner", merged)
        self.assertNotIn("custom_providers", merged)

    def test_the_upgrade_converges_on_the_second_read(self) -> None:
        old = self.old_five_block(("model", "agent", "custom_providers", "webapp", "onboarding"))
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged)
        self.assertIsNone(self.mod.merge_config(merged, self.text))


class TenantAuxiliaryVisionTest(TempRoot):
    """Images ride a Private TEE vision model, not the text model (ODL-341-F1).

    An explicit ``auxiliary.vision`` backend is what makes Hermes route
    ``vision_analyze`` to the auxiliary lane (``decide_image_input_mode``
    answers ``text``) and what names the model on that lane. With the key
    absent the lane resolves to ``model.default`` — the text model — which
    returns an empty description at this token budget.

    The pin must be a managed block so a re-run writes it, and must keep the
    keys Hermes writes under the same block (``auxiliary.compression.*``).
    """

    VISION = "Qwen/Qwen3-VL-30B-A3B-Instruct"

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_aux_vision")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.seed = {"slug": "odl-test", "instance_id": "i-test",
                     "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214"}
        self.text = self.mod.render_tenant_config(self.layout, self.seed)
        self.preamble, self.blocks = self.mod.split_blocks(self.text)

    def six_block_tenant(self, auxiliary: str = "") -> str:
        """The config this program wrote before this card: six blocks, no auxiliary."""
        order = ("model", "agent", "custom_providers", "dashboard", "webapp", "onboarding")
        lines = [*self.preamble, "_config_version: 52"]
        for key in order:
            if key == "model":
                lines += old_model_block()
            elif key == "custom_providers":
                lines += old_custom_providers_block()
            else:
                lines += self.blocks[key]
        lines += self.blocks["display"]
        if auxiliary:
            lines += auxiliary.splitlines()
        return "\n".join(lines) + "\n"

    def test_the_template_pins_the_private_tee_vision_model(self) -> None:
        self.assertIn("auxiliary", self.blocks, "the tenant config carries no auxiliary block")
        self.assertIn(f"model: {self.VISION}",
                      settings_of(self.mod, self.blocks["auxiliary"]))

    def test_the_block_pins_every_auxiliary_task_to_near_e2ee(self) -> None:
        # ADR-013 §6.1: an explicit provider on every task fails closed instead
        # of walking a fallback chain; transient_retries is 0; no task carries
        # a base_url (which would downgrade the plugin to custom + OpenAI).
        tasks = ("vision", "compression", "approval", "review", "mcp",
                 "title_generation", "memory_query_rewrite", "tts_audio_tags",
                 "voice_chat", "triage_specifier", "kanban_decomposer",
                 "profile_describer", "goal_judge", "group_router", "curator",
                 "monitor", "background_review", "moa_reference", "moa_aggregator")
        flat = settings_of(self.mod, self.blocks["auxiliary"])
        self.assertIn("transient_retries: 0", flat)
        self.assertEqual(flat.count("provider: near-e2ee"), len(tasks))
        for task in tasks:
            self.assertIn(f"{task}:", flat, f"auxiliary task {task} is not pinned")
        self.assertIn(f"model: {self.VISION}", flat)
        self.assertNotIn("hermes_mini_narration", self.text)
        lines = self.blocks["auxiliary"]
        paths = self.mod.line_paths(lines)
        self.assertFalse(any(path and path.startswith("auxiliary.")
                             and path.endswith(".base_url")
                             for path in paths))

    def test_auxiliary_is_a_managed_block(self) -> None:
        self.assertIn("auxiliary", self.mod.MANAGED_KEYS)

    def test_plugins_is_a_managed_block(self) -> None:
        # A managed block, so both lists are written by the installer and an
        # owner's entries survive every re-run; the catalog is never used. No
        # plugin ships since ODL-1040 retired the vendored one, so the template
        # writes two empty lists and the retired name never comes back.
        self.assertIn("plugins", self.mod.MANAGED_KEYS)
        self.assertIn("plugins", self.blocks)
        self.assertEqual(settings_of(self.mod, self.blocks["plugins"]),
                         ["plugins:", "auto_apply: false",
                          "auto_update_check_hours: 0", "enabled: []",
                          "disabled: []"])
        self.assertNotIn("hermes-mini", self.text)

    def test_the_header_comment_names_every_managed_block(self) -> None:
        # The header rides the `_config_version` block once rendered (the first
        # top-level key ends the preamble), so read the whole text.
        listed = [line.split("*")[1].strip().split()[0]
                  for line in self.text.splitlines() if line.startswith("#   * ")]
        self.assertEqual(sorted(listed), sorted(self.mod.MANAGED_KEYS))
        self.assertIn("Eight managed blocks", self.text)

    def test_nous_is_a_managed_block_pinning_guest_false(self) -> None:
        # ODL-1105: the free Nous identity is never set up. The block is
        # managed, and the seven-key E1 signature stays as it is so an E1
        # tenant without `nous` is merged rather than replaced.
        self.assertIn("nous", self.mod.MANAGED_KEYS)
        self.assertIn("nous", self.blocks)
        self.assertEqual(settings_of(self.mod, self.blocks["nous"]),
                         ["nous:", "guest: false"])
        self.assertEqual(self.mod.E1_TENANT_KEYS,
                         ("model", "agent", "dashboard", "webapp", "onboarding",
                          "auxiliary", "plugins"))
        self.assertIn("free Nous identity is never set up", self.text)

    def test_a_six_block_tenant_gains_the_pin_and_keeps_compression(self) -> None:
        old = self.six_block_tenant(
            "auxiliary:\n  compression:\n    enabled: true\n"
            "    model: vendor/compress-1")
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged, "the upgrade read as converged and wrote nothing")
        _, blocks = self.mod.split_blocks(merged)
        flat = settings_of(self.mod, blocks["auxiliary"])
        self.assertIn(f"model: {self.VISION}", flat)
        self.assertIn("provider: near-e2ee", flat)
        self.assertIn("  compression:", merged)
        self.assertIn("    enabled: true", merged)
        # `compression.model` sits at the same depth as `vision.model`: the
        # merge must tell the two paths apart and keep Hermes's value.
        self.assertIn("    model: vendor/compress-1", merged)
        self.assertIn("_config_version: 52", merged)
        self.assertEqual(merged.count("auxiliary:"), 1)
        self.assertNotIn("custom_providers", merged)
        self.assertIsNone(self.mod.merge_config(merged, self.text),
                          "the upgrade does not converge on the second read")

    def test_a_frontier_vision_pin_is_replaced_and_compression_stays(self) -> None:
        # The pin was briefly a Frontier-tier model, which is not a TEE.
        old = self.six_block_tenant(
            "auxiliary:\n  vision:\n    model: anthropic/claude-haiku-4-5\n"
            "  compression:\n    enabled: true")
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged)
        _, blocks = self.mod.split_blocks(merged)
        vision = [line.split(":", 1)[1].strip().strip('"')
                  for line in blocks["auxiliary"] if line.startswith("    model:")]
        self.assertEqual(vision, [self.VISION])
        self.assertNotIn("claude-haiku", merged)
        self.assertIn("    enabled: true", merged)


class TenantProviderRouteTest(TempRoot):
    """ODL-1084: the tenant template routes through the near-e2ee plugin.

    The plaintext `custom` provider + `custom_providers` "Near AI" block is
    gone; every lane is pinned to near-e2ee; the pre-E1 shape merges to the
    new one and drops the plaintext route (ADR-013 §6.3); the installer
    embeds the plugin tree and resolves the Hermes dependency venv by the
    launcher's own rule.
    """

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_provider_route")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.seed = {"slug": "odl-test", "instance_id": "i-test",
                     "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214"}
        self.text = self.mod.render_tenant_config(self.layout, self.seed)
        self.preamble, self.blocks = self.mod.split_blocks(self.text)

    def test_the_model_block_names_near_e2ee_and_no_custom_providers(self) -> None:
        flat = settings_of(self.mod, self.blocks["model"])
        self.assertIn("provider: near-e2ee", flat)
        self.assertIn("default: deepseek-ai/DeepSeek-V4.1-Flash-1214", flat)
        self.assertIn("base_url: https://cloud-api.near.ai/v1", flat)
        self.assertNotIn("custom_providers", self.blocks)
        self.assertNotIn("custom_providers", self.text)
        self.assertNotIn("fallback_providers", self.text)
        self.assertNotIn("fallback_model", self.text)
        self.assertNotIn("- name: Near AI", self.text)
        self.assertNotIn("key_env:", self.text)
        self.assertIn("no local proxy", self.text)
        self.assertIn("provider_tee receipt", self.text)

    def test_an_old_tenant_merges_to_e1_and_drops_the_plaintext_route(self) -> None:
        old = "\n".join([
            *self.preamble,
            "_config_version: 52",
            *old_model_block(),
            *self.blocks["agent"],
            *old_custom_providers_block(),
            *self.blocks["dashboard"],
            *self.blocks["webapp"],
            *self.blocks["onboarding"],
            "auxiliary:",
            "  vision:",
            "    base_url: https://cloud-api.near.ai/v1",
            '    model: "Qwen/Qwen3-VL-30B-A3B-Instruct"',
            *self.blocks["plugins"],
            *self.blocks["display"],
            "owner_key: kept",
            "",
        ])
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged)
        self.assertNotIn("custom_providers", merged)
        self.assertNotIn("name: Near AI", merged)
        self.assertIn('provider: "near-e2ee"', merged)
        self.assertIn("owner_key: kept", merged)
        _, blocks = self.mod.split_blocks(merged)
        self.assertIn("provider: near-e2ee", settings_of(self.mod, blocks["model"]))
        aux = settings_of(self.mod, blocks["auxiliary"])
        self.assertEqual(aux.count("provider: near-e2ee"), 19)
        self.assertFalse(any(line.startswith("base_url:") for line in aux))
        self.assertIsNone(self.mod.merge_config(merged, self.text))

    def test_a_drifted_e1_provider_is_rewritten_and_owner_keys_survive(self) -> None:
        drifted = self.text.replace('  provider: "near-e2ee"', '  provider: "custom"')
        drifted = drifted.replace('  base_url: "https://cloud-api.near.ai/v1"\n',
                                  '  base_url: "https://cloud-api.near.ai/v1"\n'
                                  '  models:\n    x/y: {}\n', 1)
        merged = self.mod.merge_config(drifted, self.text)
        self.assertIsNotNone(merged)
        self.assertIn('  provider: "near-e2ee"', merged)
        self.assertIn("  models:", merged)
        self.assertIsNone(self.mod.merge_config(merged, self.text))

    def test_a_seven_block_e1_tenant_gains_nous_and_keeps_its_own(self) -> None:
        # A tenant config written before the `nous` block existed: the seven E1
        # blocks and one owner key. The merge appends `nous` in place, keeps
        # every other block and the owner key, and converges on the next run.
        lines = [*self.preamble, "_config_version: 52"]
        for key, block in self.blocks.items():
            if key != "nous":
                lines += block
        old = "\n".join(lines) + "\nowner_key: kept\n"
        self.assertNotIn("nous:", old)
        merged = self.mod.merge_config(old, self.text)
        self.assertIsNotNone(merged, "the upgrade read as converged and wrote nothing")
        self.assertIn("nous:\n  guest: false", merged)
        self.assertEqual(merged.count("nous:"), 1)
        self.assertIn("owner_key: kept", merged)
        _, blocks = self.mod.split_blocks(merged)
        self.assertEqual(settings_of(self.mod, blocks["nous"]),
                         ["nous:", "guest: false"])
        self.assertIn("provider: near-e2ee", settings_of(self.mod, blocks["model"]))
        self.assertIsNone(self.mod.merge_config(merged, self.text),
                          "the upgrade does not converge on the second read")

    def test_the_installer_embeds_the_plugin_tree_byte_for_byte(self) -> None:
        expected = {"plugin.yaml", "__init__.py", "README.md"}
        self.assertEqual({name for name, _pin, _text in self.mod.NEAR_E2EE_PLUGIN_FILES}, expected)
        for name, pin, text in self.mod.NEAR_E2EE_PLUGIN_FILES:
            source = (ROOT / "plugins" / "model-providers" / "near-e2ee" / name).read_bytes()
            self.assertEqual(source, text.encode("utf-8"), name)
            self.assertEqual(hashlib.sha256(source).hexdigest(), pin, name)

    def _tenant_lookup(self, absent: bool = False):
        """Patch `pwd.getpwnam` for the scratch layout's `tenant` user.

        The CI runner has no OS user named `tenant` (run 52165750165); this
        host does, which is why the gate passed locally. The write test stands
        the current process's uid/gid in for the absent user; the fail-closed
        test makes the lookup raise KeyError the way the runner answers.
        """
        real = self.mod.pwd.getpwnam
        if absent:
            def lookup(name):
                if name == self.layout.user:
                    raise KeyError(name)
                return real(name)
        else:
            owner = pwd.struct_passwd(("tenant", "x", os.geteuid(), os.getegid(),
                                       "", "/", "/usr/sbin/nologin"))

            def lookup(name):
                return owner if name == self.layout.user else real(name)
        return mock.patch.object(self.mod.pwd, "getpwnam", side_effect=lookup)

    def test_the_plugin_is_written_under_hermes_home_and_converges(self) -> None:
        layout = self.layout
        with self._tenant_lookup():
            self.assertTrue(self.mod.ensure_near_e2ee_plugin(layout, False))
        target = layout.hermes_home / "plugins" / "model-providers" / "near-e2ee"
        for name, pin, text in self.mod.NEAR_E2EE_PLUGIN_FILES:
            data = (target / name).read_bytes()
            self.assertEqual(data, text.encode("utf-8"))
            self.assertEqual(hashlib.sha256(data).hexdigest(), pin)
            self.assertEqual((target / name).stat().st_mode & 0o777, 0o644)
        layout.hermes_home.chmod(0o755)
        with self._tenant_lookup():
            self.assertFalse(self.mod.ensure_near_e2ee_plugin(layout, False),
                             "a converged write must read `same`")

    def test_a_missing_tenant_user_is_refused_without_writing(self) -> None:
        layout = self.layout
        target = self.mod.near_e2ee_plugin_target(layout)
        with self._tenant_lookup(absent=True), self.assertRaises(SystemExit) as ctx:
            self.mod.ensure_near_e2ee_plugin(layout, False)
        self.assertEqual(str(ctx.exception), "error: user tenant does not exist")
        self.assertFalse(target.exists(), "fail-closed: nothing written without the user")

    def _fake_hermes_env(self, layout) -> "Path":
        state = self.mod.hermes_install_state_dir(layout)
        env = state / "environments" / "gen-1" / "venv"
        env.mkdir(parents=True)
        (env / "pyvenv.cfg").write_text("version_info = 3.14.9\n", encoding="utf-8")
        (state / "facts.json").write_text(json.dumps({
            "schema": 1, "packages": {"venv": {"environment": str(env)}}}),
            encoding="utf-8")
        return env

    def test_the_dependency_venv_is_the_one_hermes_selects(self) -> None:
        layout = self.layout
        convoy = layout.install_dir
        convoy.mkdir(parents=True)
        env = self._fake_hermes_env(layout)
        state = self.mod.hermes_install_state_dir(layout)
        self.assertEqual(state.name, hashlib.sha256(
            os.path.realpath(str(convoy)).encode("utf-8")).hexdigest()[:16])
        self.assertEqual(self.mod.hermes_dependency_venv(layout), env.resolve())
        uv_dir = layout.hermes_home / "tools" / "uv-0.13.5-linux-x64"
        uv_dir.mkdir(parents=True)
        (uv_dir / "uv").write_text("#!/bin/sh\n", encoding="utf-8")
        (uv_dir / "uv").chmod(0o755)
        self.assertEqual(self.mod.hermes_uv(layout), uv_dir / "uv")

    def test_a_missing_facts_record_is_refused_loudly(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            self.mod.hermes_dependency_venv(self.layout)
        self.assertIn("facts.json", str(ctx.exception))

    def test_an_environment_outside_the_state_dir_is_refused(self) -> None:
        layout = self.layout
        state = self.mod.hermes_install_state_dir(layout)
        outside = self.tmp / "elsewhere" / "venv"
        outside.mkdir(parents=True)
        (outside / "pyvenv.cfg").write_text("version_info = 3.14.9\n", encoding="utf-8")
        state.mkdir(parents=True)
        (state / "facts.json").write_text(json.dumps({
            "schema": 1, "packages": {"venv": {"environment": str(outside)}}}),
            encoding="utf-8")
        with self.assertRaises(SystemExit) as ctx:
            self.mod.hermes_dependency_venv(layout)
        self.assertIn("outside", str(ctx.exception))

    def test_the_installer_writes_no_aggregator_key_or_nous_auth(self) -> None:
        env_text = self.mod.render_env("tenant", "scrypt$1$2$3$c2FsdA==$ZGtraw==", "ab" * 48)
        for forbidden in ("OPENROUTER_API_KEY", "DEEPINFRA_API_KEY"):
            self.assertNotIn(forbidden, env_text)
            self.assertNotIn(forbidden, self.text)
        self.assertNotIn("fallback_providers", self.text)
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertNotIn("auth.json", source)

    def test_the_plugin_manifest_keeps_hermes_out_of_its_python_runtime(self) -> None:
        # Measured on the pinned Hermes (d654ed7c): python_dependencies alone
        # makes PM workspace-solve nearai-inference-sdk==0.6.0 against
        # ruamel.yaml 0.18.16, disable the plugin and rebuild a venv without
        # the SDK (`Unknown provider 'near-e2ee'`). python_runtime: external
        # tells Hermes the signed installer owns this runtime (ADR-013 §4.4).
        text = (ROOT / "plugins" / "model-providers" / "near-e2ee" / "plugin.yaml").read_text(
            encoding="utf-8")
        self.assertIn("python_runtime: external\n", text)
        self.assertIn("  - nearai-inference-sdk==0.6.0\n", text)
        embedded = {name: body for name, _pin, body in self.mod.NEAR_E2EE_PLUGIN_FILES}
        self.assertIn("python_runtime: external\n", embedded["plugin.yaml"])

    def test_the_plugin_readme_gives_the_general_user_sdk_step(self) -> None:
        text = (ROOT / "plugins" / "model-providers" / "near-e2ee" / "README.md").read_text(
            encoding="utf-8")
        self.assertIn('--python "$VENV/bin/python" nearai-inference-sdk==0.6.0', text)
        self.assertIn("hermes plugins install Odile-AI/odile/plugins/model-providers/near-e2ee\n",
                      text)
        self.assertNotIn("--yes-deps", text)
        embedded = {name: body for name, _pin, body in self.mod.NEAR_E2EE_PLUGIN_FILES}
        self.assertEqual(embedded["README.md"], text)


class SmokeTurnKeyEnvTest(TempRoot):
    """The smoke chat gets the same environment the agent unit reads.

    The near-e2ee provider (like the pre-E1 custom_providers key_env row) reads
    the tenant key from the process environment; odile-agent.service gets it
    from EnvironmentFile=/etc/odile/key.env, and the standalone `hermes chat`
    smoke turn needs the same variable or the provider answers no credential.
    """

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_smoke_env")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.layout.etc.mkdir(parents=True, exist_ok=True)
        self.layout.key_env.write_text(
            "HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY=near-fixture-key\n", encoding="utf-8")
        self.layout.workspace.mkdir(parents=True, exist_ok=True)

    def test_the_smoke_turn_carries_the_key_env(self) -> None:
        seen: dict = {}

        def fake_as_user(layout, command, **kwargs):
            seen["extra_env"] = kwargs.get("extra_env")
            (layout.workspace / "smoke.txt").write_text("odile-smoke-ok\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, stdout="odile-smoke-ok\n", stderr="")

        out = io.StringIO()
        with mock.patch.object(self.mod, "as_user", fake_as_user), \
                mock.patch.object(self.mod, "ensure_cron_smoke", lambda layout: True), \
                contextlib.redirect_stdout(out):
            self.assertTrue(self.mod.run_smoke(self.layout, "tenant", None, False))
        self.assertEqual(seen["extra_env"].get("HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY"),
                         "near-fixture-key")

    def test_no_key_file_means_no_extra_env(self) -> None:
        self.layout.key_env.unlink()
        seen: dict = {}

        def fake_as_user(layout, command, **kwargs):
            seen["extra_env"] = kwargs.get("extra_env")
            (layout.workspace / "smoke.txt").write_text("odile-smoke-ok\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, stdout="odile-smoke-ok\n", stderr="")

        out = io.StringIO()
        with mock.patch.object(self.mod, "as_user", fake_as_user), \
                mock.patch.object(self.mod, "ensure_cron_smoke", lambda layout: True), \
                contextlib.redirect_stdout(out):
            self.assertTrue(self.mod.run_smoke(self.layout, "tenant", None, False))
        self.assertEqual(seen["extra_env"], {})


class OptionalUnitToleranceTest(TempRoot):
    """A failed report must not stop the agent restart that makes config live."""

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_copy_units")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.layout.access_report_unit.parent.mkdir(parents=True, exist_ok=True)
        self.layout.access_report_unit.write_text("unit\n", encoding="utf-8")
        self.calls: list[list[str]] = []

    def fake_run(self, argv, *_, check=False, **__):
        self.calls.append(list(argv))
        unit = argv[2] if len(argv) > 2 else ""
        status = 0
        stdout = ""
        stderr = ""
        if argv[:2] == ["systemctl", "is-enabled"]:
            stdout = "enabled\n"
        elif argv[:2] == ["systemctl", "is-active"]:
            stdout = "active\n" if unit == "odile-agent" else "inactive\n"
        elif argv[:3] == ["systemctl", "start", "odile-access-report"]:
            status = 1
            stderr = "Job for odile-access-report.service failed\n"
        if check and status != 0:
            # the real run() raises; the fake must too or the tolerance is untested
            raise RuntimeError(f"{' '.join(argv)} failed ({status}): {stderr.strip()}")
        return subprocess.CompletedProcess(argv, status, stdout=stdout, stderr=stderr)

    def drive(self, **kwargs):
        out = io.StringIO()
        with mock.patch.object(self.mod, "run", self.fake_run), \
                mock.patch.object(self.mod, "wait_for_webapp", lambda *a, **k: True), \
                contextlib.redirect_stdout(out):
            self.mod.ensure_systemd_services(self.layout, False, False, **kwargs)
        return out.getvalue()

    def test_the_agent_is_restarted_after_a_failed_report(self) -> None:
        text = self.drive(gateway_changed=True)
        self.assertIn(["systemctl", "start", "odile-access-report"], self.calls)
        self.assertIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertLess(
            self.calls.index(["systemctl", "start", "odile-access-report"]),
            self.calls.index(["systemctl", "restart", "odile-agent"]))
        self.assertIn("odile-access-report", text)
        self.assertIn("FAIL", text)

    def test_a_converged_boot_still_leaves_the_agent_alone(self) -> None:
        text = self.drive(gateway_changed=False)
        self.assertNotIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertNotIn(["systemctl", "start", "odile-agent"], self.calls)
        self.assertIn("FAIL", text)

    def test_the_old_three_argument_call_still_starts_the_agent(self) -> None:
        # ensure_systemd_services is called with unit changes only in older
        # call sites; the default keeps their meaning.
        out = io.StringIO()
        with mock.patch.object(self.mod, "run", self.fake_run), \
                mock.patch.object(self.mod, "wait_for_webapp", lambda *a, **k: True), \
                contextlib.redirect_stdout(out):
            self.mod.ensure_systemd_services(self.layout, False, True)
        self.assertIn(["systemctl", "restart", "odile-agent"], self.calls)


class GatewayKeyOrderTest(TempRoot):
    """A key file the gateway never read is a restart, not an expired key.

    Measured on the demo tenant's first boot (t_bf6092d7): ``odile-agent`` is
    enabled in the image and starts at boot, the release installer writes
    ``/etc/odile/key.env`` later in the same boot, and the smoke's chat turn
    answered ``Provider said: HTTP 401: Invalid or expired API key``. Restarting
    the unit by hand fixed it. So the key file is a gateway start input like the
    unit, the config and the ``.env`` — and a first boot can leave the unit
    ``activating``, where the old code ran ``systemctl start`` (a no-op on the
    process already running) instead of ``restart``.

    The run's fake ``systemctl`` never starts a process: it reports the state
    the boot left behind (active, a main PID, that PID's environment), which is
    what decides whether the installer converged.
    """

    def setUp(self) -> None:
        super().setUp()
        self.mod = load_module(INSTALLER, "odile_install_copy_key_order")
        self.layout = tenant_layout_for(self.mod, self.tmp / "root")
        self.layout.unit_target.parent.mkdir(parents=True, exist_ok=True)
        self.layout.unit_target.write_text("unit\n", encoding="utf-8")
        self.proc = self.tmp / "proc"
        (self.proc / "4242").mkdir(parents=True)
        self.calls: list[list[str]] = []
        self.state = {"active": "active", "pid": "4242"}
        self.key_present_at_restart: list[bool] = []

    def fake_run(self, argv, *_, check=False, **__):
        self.calls.append(list(argv))
        if argv[:2] == ["systemctl", "restart"]:
            self.key_present_at_restart.append(self.layout.key_env.is_file())
            # A restart is the unit's next exec: the fake reads the file the
            # real systemd would read through EnvironmentFile=.
            if self.layout.key_env.is_file():
                self.write_gateway_environ(self.mod.env_values(
                    self.layout.key_env.read_text(encoding="utf-8")))
        stdout = ""
        if argv[:2] == ["systemctl", "is-enabled"]:
            stdout = "enabled\n"
        elif argv[:2] == ["systemctl", "is-active"]:
            stdout = f"{self.state['active']}\n"
        elif argv[:2] == ["systemctl", "show"]:
            stdout = f"{self.state['pid']}\n"
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    def write_gateway_environ(self, values: dict[str, str]) -> None:
        """What the gateway's process holds at exec, as /proc/<pid>/environ."""
        body = b"".join(f"{name}={value}\0".encode("utf-8") for name, value in values.items())
        (self.proc / self.state["pid"] / "environ").write_bytes(body)

    def write_key(self) -> bool:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return self.mod.ensure_key_env(
                self.layout, {"near_api_key": "near-fixture-" + "k" * 32}, False)

    def converge(self, *, units_changed: bool = False, **kwargs):
        out = io.StringIO()
        with mock.patch.object(self.mod, "run", self.fake_run), \
                mock.patch.object(self.mod, "wait_for_webapp", lambda *a, **k: True), \
                mock.patch.object(self.mod, "PROC", self.proc), \
                contextlib.redirect_stdout(out):
            changed = self.mod.ensure_systemd_services(
                self.layout, False, units_changed, **kwargs)
        return changed, out.getvalue()

    def test_the_key_write_is_what_restarts_the_gateway(self) -> None:
        # The running gateway is the boot's own: it started before the file.
        self.write_gateway_environ({"HOME": "/home/tenant"})
        self.assertTrue(self.write_key())
        moved, reason = self.mod.gateway_start_inputs(self.layout, key_changed=True)
        self.assertTrue(moved)
        self.assertIn(str(self.layout.key_env), reason)
        changed, text = self.converge(gateway_changed=moved, gateway_reason=reason)
        self.assertIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertIn(str(self.layout.key_env), text)
        self.assertEqual(self.key_present_at_restart, [True])
        self.assertTrue(changed)

    def test_a_gateway_running_without_the_key_is_restarted_even_when_nothing_moved(
            self) -> None:
        self.assertTrue(self.write_key())          # the file is right …
        self.write_gateway_environ({"HOME": "/home/tenant"})   # … the process is not
        changed, text = self.converge(gateway_changed=False)
        self.assertIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertIn("HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY", text)
        self.assertTrue(changed)

    def test_a_starting_unit_with_a_changed_input_is_restarted_not_started(self) -> None:
        self.state["active"] = "activating"
        self.write_gateway_environ({"HOME": "/home/tenant"})
        self.converge(units_changed=True)
        self.assertIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertNotIn(["systemctl", "start", "odile-agent"], self.calls)

    def test_a_converged_gateway_holding_the_key_is_left_alone(self) -> None:
        self.assertTrue(self.write_key())
        self.write_gateway_environ(self.mod.env_values(
            self.layout.key_env.read_text(encoding="utf-8")))
        changed, text = self.converge(gateway_changed=False)
        self.assertFalse(changed)
        self.assertNotIn(["systemctl", "restart", "odile-agent"], self.calls)
        self.assertNotIn(["systemctl", "start", "odile-agent"], self.calls)
        self.assertIn("same         odile-agent active", text)


class ReleaseSetupInvocationTest(TempRoot):
    """The boot install converges and keeps the machine's public host."""

    def setUp(self) -> None:
        super().setUp()
        self.cmdline = self.tmp / "cmdline"
        self.cmdline.write_text(
            "BOOT_IMAGE=test odile.token=" + "a" * 64
            + " bb.iid=i-test bb.host=odl-test\n", encoding="utf-8")
        self.pin = self.tmp / "pin.json"
        self.pin.write_text(json.dumps({"uki_signed": {"measurement": MEASUREMENT}}),
                            encoding="utf-8")
        self.attest = self.tmp / "attest.json"
        self.attest.write_text(json.dumps({"measurement": MEASUREMENT}), encoding="utf-8")
        self.argv_file = self.tmp / "argv.json"
        self.installer = self.tmp / "installer.py"
        self.installer.write_text(
            "#! /usr/bin/python3\n"
            "import json, sys\n"
            f"json.dump(sys.argv[1:], open({str(self.argv_file)!r}, 'w'))\n"
            "sys.exit(0)\n", encoding="utf-8")
        self.installer.chmod(0o755)
        self.signature = self.tmp / "installer.sig"
        self.signature.write_text("sig\n", encoding="utf-8")
        self.pubkey = self.tmp / "signing-key.pub"
        self.pubkey.write_text("pub\n", encoding="utf-8")
        self.log = self.tmp / "release-setup.log"
        self.done = self.tmp / "state" / "release-setup.done"

    def run_script(self, *argv: str, **extra: str) -> subprocess.CompletedProcess[str]:
        # The script also checks the boot's access report (ODL-947). This class
        # is about the installer argv, so give it a healthy report and an
        # `active` unit: a fresh file and a stub `systemctl` in PATH.
        report = self.tmp / "access-report.txt"
        report.write_text("read from your machine\n", encoding="utf-8")
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        systemctl = bindir / "systemctl"
        systemctl.write_text("#! /bin/sh\nprintf 'active\\n'\nexit 0\n", encoding="utf-8")
        systemctl.chmod(0o755)
        env = {
            "PATH": str(bindir) + ":" + os.environ.get("PATH", "/usr/bin:/bin"),
            "ODILE_RELEASE_CMDLINE": str(self.cmdline),
            "ODILE_RELEASE_PIN": str(self.pin),
            "ODILE_RELEASE_ATTEST": str(self.attest),
            "ODILE_RELEASE_INSTALLER": str(self.installer),
            "ODILE_RELEASE_SIGNATURE": str(self.signature),
            "ODILE_RELEASE_PUBKEY": str(self.pubkey),
            "ODILE_RELEASE_LOG": str(self.log),
            "ODILE_RELEASE_DONE": str(self.done),
            "ODILE_RELEASE_REPORT": str(report),
            "ODILE_RELEASE_UNIT": "odile-access-report",
            "ODILE_RELEASE_REPORT_WAIT": "0",
        }
        env.update(extra)
        return subprocess.run(["sh", str(SETUP)] + list(argv),
                              env=env, text=True, capture_output=True, timeout=60)

    def test_the_boot_install_needs_no_recovery_file_confirmation(self) -> None:
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = json.loads(self.argv_file.read_text(encoding="utf-8"))
        self.assertNotIn("--i-have-copied-it", argv,
                         "v3.13 retires the copied-it gate with the file")
        self.assertEqual(argv[argv.index("--public-url") + 1],
                         "https://odl-test.odile.fyi")

    def test_the_owner_declared_public_host_is_kept(self) -> None:
        result = self.run_script(ODILE_RELEASE_PUBLIC_URL="https://demo.odile.fyi")
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = json.loads(self.argv_file.read_text(encoding="utf-8"))
        self.assertEqual(argv[argv.index("--public-url") + 1], "https://demo.odile.fyi")




class InstallerExportProgramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.installer = load_module(INSTALLER, "odile_install_copy_under_test")
        cls.generator = load_module(GENERATOR, "embed_export_under_test")
        cls.program = offboard.EXPORT_PROGRAM
        cls.bytes = cls.program.encode("utf-8")
        cls.digest = hashlib.sha256(cls.bytes).hexdigest()

    def scratch(self, tmp: str, port: int):
        return self.installer.Layout.scratch(
            root=Path(tmp), user=pwd.getpwuid(os.geteuid()).pw_name,
            webapp_port=port, public_url=f"http://copy.test:{port}",
        )

    def test_the_embedded_copy_is_the_offboard_program_byte_for_byte(self):
        self.assertEqual(self.installer.EXPORT_PROGRAM_SOURCE, self.program)
        self.assertEqual(self.installer.EXPORT_PROGRAM_SHA256, self.digest)

    def test_the_generator_renders_exactly_the_block_the_installer_carries(self):
        block = self.generator.render_block(self.bytes)
        self.assertIn(block, INSTALLER.read_text(encoding="utf-8"))

    def test_the_copy_is_what_odilectl_export_script_prints(self):
        # `export --script` prints the guest program and reads nothing from a
        # tenant, but the CLI loads its config before the command runs. On a
        # machine with no /root/.odile/config.yaml (CI, a fresh clone) the
        # command exits 5; give it a minimal one so the test measures the
        # bytes, not the host.
        with tempfile.TemporaryDirectory(prefix="odile-export-config-") as tmp:
            config = Path(tmp) / "config.yaml"
            config.write_text("provider: servury\n", encoding="utf-8")
            config.chmod(0o600)
            result = subprocess.run(
                [sys.executable, "-m", "odilectl", "export", "odl-copy-test",
                 "--script", "--config", str(config)],
                cwd=ROOT, capture_output=True, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(result.stdout, self.bytes)

    def test_the_placement_writes_0755_and_a_second_run_reads_same(self):
        with tempfile.TemporaryDirectory(prefix="odile-export-copy-") as tmp:
            layout = self.scratch(tmp, 9148)
            self.assertTrue(self.installer.ensure_export_program(layout, False))
            target = Path(tmp) / "usr/local/bin/odile-export"
            self.assertTrue(target.is_file())
            self.assertEqual(target.stat().st_mode & 0o777, 0o755)
            self.assertEqual(target.read_bytes(), self.bytes)
            self.assertFalse(self.installer.ensure_export_program(layout, False))

    def test_a_one_byte_edit_to_the_copy_is_refused_before_anything_is_written(self):
        with tempfile.TemporaryDirectory(prefix="odile-export-edit-") as tmp:
            layout = self.scratch(tmp, 9149)
            original = self.installer.EXPORT_PROGRAM_SOURCE
            try:
                self.installer.EXPORT_PROGRAM_SOURCE = original.replace(
                    "#!/bin/sh", "#!/bin/sg", 1)
                with self.assertRaises(SystemExit):
                    self.installer.ensure_export_program(layout, False)
            finally:
                self.installer.EXPORT_PROGRAM_SOURCE = original
            self.assertFalse((Path(tmp) / "usr/local/bin/odile-export").exists())

    def test_the_manifest_names_the_program_it_places(self):
        result = subprocess.run([sys.executable, str(INSTALLER), "--manifest"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        document = json.loads(result.stdout)
        self.assertEqual(document["export_program_sha256"], self.digest)


class InstallerVerifySurfaceTest(unittest.TestCase):
    """The /verify program and template the signed installer carries (t_4fcd465f).

    The page moved off the first-visit service: the installer now embeds
    `verify/verify.py` and `templates/verify.html`, places them under
    `/usr/local/lib/odile/`, and splices one exact Caddy route to the program's
    own loopback port. These tests load the installer and the generator and
    check the copy, the pin, the placement and a one-byte edit.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.installer = load_module(INSTALLER, "odile_install_verify_copy_under_test")
        cls.generator = load_module(ROOT / "installer" / "embed_verify.py",
                                    "embed_verify_under_test")
        cls.program = (ROOT / "verify" / "verify.py").read_bytes()
        cls.template = (ROOT / "templates" / "verify.html").read_bytes()

    def scratch(self, tmp: str, port: int):
        return self.installer.Layout.scratch(
            root=Path(tmp), user=pwd.getpwuid(os.geteuid()).pw_name,
            webapp_port=port, public_url=f"http://verify.test:{port}",
        )

    def test_the_embedded_program_and_template_are_the_reviewed_files(self):
        self.assertEqual(self.installer.VERIFY_PROGRAM.encode("utf-8"), self.program)
        self.assertEqual(self.installer.VERIFY_TEMPLATE.encode("utf-8"), self.template)
        self.assertEqual(self.installer.VERIFY_PROGRAM_SHA256,
                         hashlib.sha256(self.program).hexdigest())
        self.assertEqual(self.installer.VERIFY_TEMPLATE_SHA256,
                         hashlib.sha256(self.template).hexdigest())

    def test_the_generator_renders_exactly_the_block_the_installer_carries(self):
        block = self.generator.render_block(
            self.program, self.template,
            (ROOT / "installer" / "access_report.sh").read_bytes(),
            (ROOT / "scripts" / "verify_and_unlock.sh").read_bytes(),
            (ROOT / "scripts" / "audit.py").read_bytes())
        self.assertIn(block, INSTALLER.read_text(encoding="utf-8"))

    def test_the_placement_writes_0755_and_0644_and_a_second_run_reads_same(self):
        with tempfile.TemporaryDirectory(prefix="odile-verify-surface-") as tmp:
            layout = self.scratch(tmp, 9158)
            self.assertTrue(self.installer.ensure_verify_surface(layout, False))
            program = Path(tmp) / "usr/local/lib/odile/verify.py"
            template = Path(tmp) / "usr/local/lib/odile/verify.html"
            self.assertEqual(program.stat().st_mode & 0o777, 0o755)
            self.assertEqual(template.stat().st_mode & 0o777, 0o644)
            self.assertEqual(program.read_bytes(), self.program)
            self.assertEqual(template.read_bytes(), self.template)
            self.assertFalse(self.installer.ensure_verify_surface(layout, False))

    def test_a_one_byte_edit_to_either_copy_is_refused(self):
        for name in ("VERIFY_PROGRAM", "VERIFY_TEMPLATE"):
            with self.subTest(constant=name), \
                    tempfile.TemporaryDirectory(prefix="odile-verify-edit-") as tmp:
                layout = self.scratch(tmp, 9159)
                original = getattr(self.installer, name)
                try:
                    setattr(self.installer, name, original.replace("a", "b", 1))
                    with self.assertRaises(SystemExit):
                        self.installer.ensure_verify_surface(layout, False)
                finally:
                    setattr(self.installer, name, original)
                template_path = Path(tmp) / "usr/local/lib/odile/verify.html"
                self.assertFalse(template_path.exists(), "the tampered template was written")
                if name == "VERIFY_PROGRAM":
                    self.assertFalse((Path(tmp) / "usr/local/lib/odile/verify.py").exists(),
                                     "the tampered program was written")

    def test_the_caddy_splice_names_the_program_port_and_not_the_first_visit_one(self):
        handles = (self.installer.CADDY_VERIFY_HANDLE.format(port=8098)
                   + self.installer.CADDY_FIRST_VISIT_HANDLE.format(port=8091))
        self.assertIn("handle /verify {\n\t\theader Cache-Control \"no-store\"\n"
                      "\t\treverse_proxy 127.0.0.1:8098", handles)
        self.assertNotIn("handle /verify", self.installer.CADDY_FIRST_VISIT_HANDLE)
        block = self.installer.CADDY_SITE_TEMPLATE.format(
            begin="odile-odl-test", fqdn="odl-test.odile.fyi", user="odile",
            webapp_port=9120, var=Path("/var/lib/odile"), first_visit_handle=handles)
        self.assertLess(block.index("handle /attestation"),
                        block.index("handle /verify {"))
        self.assertLess(block.index("handle /verify {"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"))
        # ODL-989's follow-up: the tenant's own Caddyfile serves /assets/* from
        # Caddy's file server over the image's staged root, Brotli first,
        # before the Webapp catch-all, so the Python worker never carries one.
        self.assertIn("handle /assets/* {\n"
                      "\t\troot * /usr/local/lib/odile/webapp\n"
                      "\t\tfile_server {\n"
                      "\t\t\tprecompressed br gzip\n"
                      "\t\t}\n"
                      '\t\theader Cache-Control "public, max-age=31536000, immutable"\n'
                      "\t}", block)
        self.assertLess(block.index("handle /assets/*"),
                        block.index("handle {\n\t\treverse_proxy 127.0.0.1:9120"))
        # The handler itself is the exact string above: no reverse_proxy inside.
        classic = self.installer.CADDY_SITE_TEMPLATE.format(
            begin="odile-odl-test", fqdn="odl-test.odile.fyi", user="odile",
            webapp_port=9120, var=Path("/var/lib/odile"), first_visit_handle="")
        self.assertNotIn("handle /verify", classic)


if __name__ == "__main__":
    unittest.main()
