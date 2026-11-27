"""Documentation must not drift from the code."""
import re
import unittest
from pathlib import Path

import helpers  # noqa: F401
from ark import __version__

ROOT = Path(__file__).resolve().parent.parent


class DocsTests(unittest.TestCase):
    def test_every_env_var_in_code_is_documented(self):
        doc = (ROOT / "docs" / "configuration.md").read_text()
        used = set()
        for p in list((ROOT / "ark").glob("*.py")) + [ROOT / "Dockerfile", ROOT / "deploy" / "entrypoint.sh"]:
            used |= set(re.findall(r"\b(?:ARK|PROOT)_[A-Z][A-Z0-9_]+", p.read_text()))
        internal = {"ARK_VM", "ARK_PROFILE_LOADED", "PROOT_URL", "PROOT_SHA256", "PROOT_TMP_DIR", "ARK_PASSWORD_PROBE"}
        missing = sorted(v for v in used - internal if v not in doc)
        self.assertEqual(missing, [], f"undocumented variables: {missing}")

    def test_every_cli_command_is_documented(self):
        doc = (ROOT / "docs" / "cli.md").read_text()
        for cmd in ("serve", "run", "chat", "sessions", "providers", "vm", "env", "passwd", "doctor"):
            self.assertIn(f"ark {cmd}", doc, cmd)

    def test_every_tool_is_documented(self):
        from ark import tools
        doc = (ROOT / "docs" / "tools.md").read_text()
        for s in tools.specs("auto"):
            name = s.get("function", s)["name"]
            self.assertIn(f"`{name}`", doc, name)

    def test_every_provider_is_documented(self):
        from ark import providers
        doc = (ROOT / "docs" / "providers.md").read_text()
        for pid in providers.PRESETS:
            self.assertIn(f"`{pid}`", doc, pid)

    def test_version_is_consistent(self):
        self.assertIn(f"version = \"{__version__}\"", (ROOT / "pyproject.toml").read_text())
        self.assertIn(f"## {__version__}", (ROOT / "CHANGELOG.md").read_text())

    def test_every_doc_file_is_linked_from_the_readme(self):
        readme = (ROOT / "README.md").read_text()
        for f in (ROOT / "docs").glob("*.md"):
            self.assertIn(f"docs/{f.name}", readme, f.name)

    def test_relative_links_resolve(self):
        for md in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), ROOT / "FEATURES.md"]:
            for target in re.findall(r"\]\(((?!https?:|#|mailto:)[^)\s#]+)", md.read_text()):
                self.assertTrue((md.parent / target).exists(), f"{md.name} links to missing {target}")


if __name__ == "__main__":
    unittest.main()
