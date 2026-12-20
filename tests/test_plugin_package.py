"""Packaging contract for the skill and its Claude Code plugin manifests.

Rules come from the Agent Skills specification (https://agentskills.io/specification)
and the Claude Code plugin reference (https://code.claude.com/docs/en/plugins-reference
and https://code.claude.com/docs/en/plugins/marketplace-reference).
These checks cover the repository layout and its supported scalar subset.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SKILL_FILES = sorted(ROOT.glob("skills/*/SKILL.md"))
SPEC_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RESERVED_PLUGIN_PREFIXES = ("claude-", "anthropic-", "anthropics-", "cc-plugin-")
RESERVED_PLUGIN_NAMES = {"claude", "anthropic", "anthropics", "claude-code", "claude-mods"}
# Whole-word uses elsewhere in a name are errors or warnings in claude plugin validate.
RESERVED_PLUGIN_WORDS = re.compile(r"(?:^|-)(?:claude|anthropics?)(?:-|$)")
BLOCK_SCALARS = {">", "|", ">-", "|-", ">+", "|+"}
RESERVED_MARKETPLACE_PREFIXES = ("claude-", "anthropic-", "claudeai-")
RESERVED_MARKETPLACE_NAMES = {
    "agent-skills", "anthropic-agent-skills", "life-sciences", "knowledge-work-plugins",
    "healthcare", "inline", "builtin", "skills-dir", "synced", "first-party-plugins",
    "financial-services-plugins", "official-claude-plugins",
}


def unique_object(pairs):
    keys = [key for key, _ in pairs]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(f"duplicate JSON keys: {duplicates}")
    return dict(pairs)


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must hold a JSON object")
    return value


def frontmatter(text: str) -> dict[str, str]:
    """Read the top-level scalar keys of a SKILL.md frontmatter block."""
    match = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not match:
        raise ValueError("SKILL.md has no frontmatter block")
    fields: dict[str, str] = {}
    block_key = None
    for line in match.group(1).splitlines():
        if not line.strip() or line[:1].isspace():
            # Indented lines continue a block scalar or belong to nested metadata.
            if block_key and line.strip():
                fields[block_key] = (fields[block_key] + " " + line.strip()).strip()
            continue
        if line.startswith("#"):
            continue
        block_key = None
        key, separator, value = line.partition(":")
        key = key.strip()
        if key in fields:
            raise ValueError(f"duplicate frontmatter key: {key}")
        if not separator or not key:
            raise ValueError(f"unreadable frontmatter line: {line!r}")
        value = value.strip()
        if not value.startswith(('"', "'")):
            value = re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()
        if value in BLOCK_SCALARS:
            block_key, value = key, ""
        elif value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("''", "'")
        elif value.lower() in {"null", "~", "true", "false"}:
            raise ValueError(f"expected a string for {key}")
        fields[key] = value
    for key in ("name", "description", "compatibility"):
        if key in fields and not fields[key].strip():
            raise ValueError(f"empty frontmatter field: {key}")
    return fields


class SkillPackageTest(unittest.TestCase):
    def setUp(self):
        self.assertEqual(len(SKILL_FILES), 1, "expected exactly one skills/<name>/SKILL.md")
        self.skill = SKILL_FILES[0]
        self.name = self.skill.parent.name
        self.text = self.skill.read_text(encoding="utf-8")
        self.fields = frontmatter(self.text)
        self.manifest_dir = ROOT / ".claude-plugin"

    def test_skill_frontmatter_follows_the_agent_skills_specification(self):
        self.assertLessEqual(set(self.fields), SPEC_KEYS, "unknown frontmatter keys")
        self.assertEqual(self.fields.get("name"), self.name, "name must match its directory")
        self.assertLessEqual(len(self.name), 64)
        self.assertTrue(KEBAB.fullmatch(self.name), "lowercase letters, digits and single hyphens only")
        description = self.fields.get("description", "")
        self.assertTrue(0 < len(description) <= 1024, f"description length {len(description)}")
        if "compatibility" in self.fields:
            self.assertTrue(0 < len(self.fields["compatibility"]) <= 500)
        lines = len(self.text.splitlines())
        self.assertLessEqual(lines, 500, "keep SKILL.md under 500 lines; move detail to references/")

    def test_rejects_ambiguous_or_empty_frontmatter(self):
        for field in ("name: other", "description: # todo", "description: '  '",
                      'description: ""', "description: null", "description: >-"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                frontmatter(f"---\nname: sample\n{field}\n---\n")

    def test_plugin_manifest_identifies_this_skill(self):
        manifest = load_json(self.manifest_dir / "plugin.json")
        self.assertEqual(manifest.get("name"), self.name)
        self.assertTrue(KEBAB.fullmatch(manifest["name"]))
        self.assertFalse(manifest["name"].startswith(RESERVED_PLUGIN_PREFIXES))
        self.assertNotIn(manifest["name"], RESERVED_PLUGIN_NAMES)
        self.assertIsNone(RESERVED_PLUGIN_WORDS.search(manifest["name"]))
        self.assertIsInstance(manifest.get("description"), str)
        self.assertTrue(manifest["description"].strip())
        self.assertEqual(manifest.get("author", {}).get("name"), "ufodia")
        # Leave the version unset for commit-based updates. Users still need
        # to update the plugin or enable marketplace auto-updates.
        self.assertNotIn("version", manifest)
        self.assertEqual(manifest.get("repository"), f"https://github.com/ufodia/{self.name}")
        for key in ("homepage",):
            if key in manifest:
                parts = urlsplit(manifest[key])
                self.assertEqual(parts.scheme, "https")
                self.assertTrue(parts.netloc)
        license_file = ROOT / "LICENSE"
        if license_file.exists():
            self.assertEqual(manifest.get("license"), "MIT")
            self.assertIn("MIT License", license_file.read_text(encoding="utf-8"))
        self.assertLessEqual(
            set(manifest), {"name", "description", "author", "homepage", "repository", "license", "keywords"},
            "use the default skills/ layout without extra plugin components",
        )

    def test_marketplace_offers_this_repository_as_one_plugin(self):
        marketplace = load_json(self.manifest_dir / "marketplace.json")
        name = marketplace.get("name", "")
        self.assertEqual(name, self.name, "the install command uses the same plugin and marketplace name")
        self.assertFalse(name.lower().startswith(RESERVED_MARKETPLACE_PREFIXES))
        self.assertNotIn(name.lower(), RESERVED_MARKETPLACE_NAMES)
        self.assertEqual(marketplace.get("owner", {}).get("name"), "ufodia")
        plugins = marketplace.get("plugins")
        self.assertIsInstance(plugins, list)
        self.assertEqual(len(plugins), 1)
        entry = plugins[0]
        self.assertEqual(entry.get("name"), self.name, "entry name must match plugin.json")
        self.assertEqual(entry.get("source"), "./")
        self.assertEqual(set(entry), {"name", "source", "description"})
        self.assertEqual(entry["description"], load_json(self.manifest_dir / "plugin.json")["description"])

    def test_documented_plugin_commands_match_the_package(self):
        commands = (
            f"/plugin marketplace add ufodia/{self.name}",
            f"/plugin install {self.name}@{self.name}",
            f"/{self.name}:{self.name}",
            f"claude plugin update {self.name}@{self.name}",
        )
        for path in (ROOT / "README.md", ROOT / "README.tr.md", ROOT / "docs/README.tr.md"):
            if path.name != "README.md" and not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            for command in commands:
                with self.subTest(readme=path.name, command=command):
                    self.assertRegex(text, rf"(?m)(?:^|`){re.escape(command)}(?:`|$)")

    def test_plugin_directory_holds_only_manifests(self):
        found = sorted(path.name for path in self.manifest_dir.iterdir())
        self.assertEqual(found, ["marketplace.json", "plugin.json"])
        self.assertFalse((ROOT / "CLAUDE.md").exists(), "claude plugin validate warns about a root CLAUDE.md")


if __name__ == "__main__":
    unittest.main()
