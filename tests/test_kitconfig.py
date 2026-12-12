"""Tests for plugin/engine/kitconfig.py (CH0108 P1 step 6)."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "plugin" / "engine"))
import kitconfig  # noqa: E402
from kitconfig import KitConfigError, load, project_root  # noqa: E402

GOOD = """\
# a comment, which JSON could not hold
[project]
name = "Demo"          # trailing comments too
repo_folder = "demo"

[version]
file = "app/version.js"
release_line = '^const RELEASE = '

[[promote.steps]]
name = "5"
shown = 1
title_words = "Build"
"""


class AdapterDir(unittest.TestCase):
    """sdlc-kit #31: [project] adapter must be a plain folder in plugin/adapters."""

    def test_empty_is_none_and_the_real_adapter_is_its_folder(self):
        self.assertIsNone(kitconfig.adapter_dir({"project.adapter": ""}))
        self.assertEqual(kitconfig.adapter_dir({"project.adapter": "supabase-netlify"}),
                         KIT / "plugin" / "adapters" / "supabase-netlify")

    def test_the_callers_plugin_folder_is_where_the_adapter_is_found(self):
        # CH0116 step 9: a process that loads engines from several kit copies keeps one
        # kitconfig; the adapter must be found in the calling engine's own kit
        with tempfile.TemporaryDirectory() as t:
            other = Path(t) / "plugin"
            (other / "adapters" / "only-here").mkdir(parents=True)
            self.assertEqual(kitconfig.adapter_dir({"project.adapter": "only-here"}, other),
                             (other / "adapters" / "only-here").resolve())
            with self.assertRaises(KitConfigError):
                kitconfig.adapter_dir({"project.adapter": "only-here"})          # not in this kit
            with self.assertRaises(KitConfigError):
                kitconfig.adapter_dir({"project.adapter": "supabase-netlify"}, other)

    def test_anything_but_a_plain_folder_name_is_refused(self):
        for value in ("../engine", "..", ".", "/tmp", str(KIT / "plugin" / "adapters" / "supabase-netlify"),
                      "supabase-netlify/../supabase-netlify", "supabase-netlify/", ".hidden", "a\\b", "nope"):
            with self.assertRaises(KitConfigError, msg=value) as cm:
                kitconfig.adapter_dir({"project.adapter": value})
            self.assertIn(f"adapter = {value!r} is not a folder in plugin/adapters", str(cm.exception))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.proj = self.tmp / "demo"
        self.proj.mkdir()
        subprocess.run(["git", "init", "-q", str(self.proj)], check=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, text):
        (self.proj / "sdlc.toml").write_text(text)


class ProjectRoot(Base):
    def test_env_wins(self):
        self.assertEqual(project_root(cwd="/", env={"CLAUDE_PROJECT_DIR": str(self.proj)}),
                         self.proj)

    def test_git_top_level_from_a_subfolder(self):
        sub = self.proj / "a" / "b"
        sub.mkdir(parents=True)
        self.assertEqual(project_root(cwd=sub, env={}), self.proj)

    def test_never_the_kits_own_location(self):
        self.assertNotEqual(project_root(cwd=self.proj, env={}), KIT)

    def test_outside_git_stops_with_advice(self):
        outside = self.tmp / "loose"
        outside.mkdir()
        with self.assertRaisesRegex(KitConfigError, "cd into the project"):
            project_root(cwd=outside, env={})

    def test_env_not_a_folder(self):
        with self.assertRaisesRegex(KitConfigError, "not a folder"):
            project_root(env={"CLAUDE_PROJECT_DIR": str(self.tmp / "missing")})


class Load(Base):
    def test_reads_toml_with_comments_and_defaults(self):
        self.write(GOOD)
        cfg = load(cwd=self.proj, env={})
        self.assertEqual(cfg.root, self.proj)
        self.assertEqual(cfg["project.name"], "Demo")
        self.assertEqual(cfg["project.workspace"], "~/Workspace/demo")
        self.assertEqual(cfg["project.scratch"], "~/demo-scratch")

    def test_given_value_beats_default(self):
        self.write(GOOD.replace('repo_folder = "demo"\n', 'repo_folder = "demo"\nscratch = "~/elsewhere"\n'))
        self.assertEqual(load(self.proj)["project.scratch"], "~/elsewhere")

    def test_missing_required_key_is_named(self):
        self.write('[project]\nname = "Demo"\n[version]\nfile = "a"\nrelease_line = "b"\n')
        with self.assertRaisesRegex(KitConfigError, r"missing required key \[project\] repo_folder"):
            load(self.proj)

    def test_wrong_type_is_named(self):
        self.write(GOOD.replace('name = "Demo"', 'name = 3'))
        with self.assertRaisesRegex(KitConfigError, r"\[project\] name must be a str, not int"):
            load(self.proj)

    def test_unknown_key_stops(self):
        self.write(GOOD.replace('repo_folder = "demo"\n', 'repo_folder = "demo"\nnmae = "typo"\n'))
        with self.assertRaisesRegex(KitConfigError, r"unknown key \[project\] nmae"):
            load(self.proj)

    def test_bad_toml(self):
        self.write("[project\n")
        with self.assertRaisesRegex(KitConfigError, "not valid TOML"):
            load(self.proj)

    def test_no_config_file(self):
        with self.assertRaisesRegex(KitConfigError, "no sdlc.toml"):
            load(self.proj)

    def test_a_malformed_step_is_named(self):
        self.write(GOOD.replace("shown = 1", 'shown = "1"'))
        with self.assertRaisesRegex(KitConfigError, r"\[promote\] steps: entry 1's shown must be a int"):
            load(self.proj)

    def test_undeclared_key_lookup_is_a_bug(self):
        self.write(GOOD)
        with self.assertRaises(KeyError):
            load(self.proj)["project.nope"]


class Docs(unittest.TestCase):
    def test_config_md_lists_exactly_the_schema(self):
        text = (KIT / "docs" / "CONFIG.md").read_text()
        documented = set(re.findall(r"^\| `([a-z_]+\.[a-z_.]+)` \|", text, re.M))
        self.assertEqual(documented, set(kitconfig.SCHEMA))


if __name__ == "__main__":
    unittest.main()
