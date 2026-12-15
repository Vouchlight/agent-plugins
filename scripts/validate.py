#!/usr/bin/env python3
"""Check the VouchLight agent plugins repo before a release.

Checks: every JSON file parses; each manifest has its required keys; the MCP URL, plugin name and
version are the same everywhere; the Agent Plugins files stay inside the spec's closed schemas;
skills, commands and rules have valid frontmatter; paths named in manifests exist; and the README's
one-click links match the MCP URL.

Usage: python scripts/validate.py [plugin root]. Exit code 0 when clean, 1 with a list of problems.
Standard library only, so it runs anywhere.
"""

from __future__ import annotations

import base64
import json
import re
import sys
import urllib.parse
from pathlib import Path

MCP_URL = "https://app.vouchlight.com/mcp"
PLUGIN_NAME = "vouchlight"
AGENT_PLUGINS_PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
AGENT_PLUGINS_MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
REGISTRY_SCHEMA = "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
REGISTRY_NAME = "com.vouchlight/vouchlight"

# Agent Plugins 1.0: plugin.json is a closed schema; each streamable-http server entry is closed too.
AGENT_PLUGINS_TOP_KEYS = {"$schema", "name", "version", "description", "author", "homepage", "repository",
                          "license", "keywords", "extensions"}
AGENT_PLUGINS_SERVER_KEYS = {"type", "url", "headers"}
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FORBIDDEN_CHARS = {chr(0x2014): "em dash"}
TEXT_SUFFIXES = {".md", ".mdc", ".json", ".py", ".svg", ".yml", ".yaml", ".toml"}


def vscode_install_link(url: str = MCP_URL) -> str:
    config = json.dumps({"name": PLUGIN_NAME, "type": "http", "url": url}, separators=(",", ":"))
    return "vscode:mcp/install?" + urllib.parse.quote(config, safe="")


def vscode_web_link(url: str = MCP_URL) -> str:
    return "https://vscode.dev/redirect?url=" + urllib.parse.quote(vscode_install_link(url), safe="")


def cursor_install_link(url: str = MCP_URL) -> str:
    config = base64.b64encode(json.dumps({"url": url}, separators=(",", ":")).encode()).decode()
    return f"cursor://anysphere.cursor-deeplink/mcp/install?name={PLUGIN_NAME}&config=" + urllib.parse.quote(
        config, safe="")


def frontmatter(text: str) -> dict[str, str] | None:
    """Top-level `key: value` pairs of a YAML frontmatter block (nested maps are kept as raw text)."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end == -1:
        return None
    out: dict[str, str] = {}
    current = None
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        if line[0] in " \t" and current:
            out[current] += "\n" + line.strip()
            continue
        key, sep, value = line.partition(":")
        if not sep:
            return None
        current = key.strip()
        out[current] = value.strip().strip('"').strip("'")
    return out


class Checker:
    def __init__(self, root: Path):
        self.root = root
        self.problems: list[str] = []
        self.json: dict[str, object] = {}

    def fail(self, where: str, msg: str) -> None:
        self.problems.append(f"{where}: {msg}")

    def load(self, rel: str) -> dict:
        data = self.json.get(rel)
        if data is None:
            self.fail(rel, "missing or not valid JSON")
            return {}
        if not isinstance(data, dict):
            self.fail(rel, "top level must be an object")
            return {}
        return data

    def require(self, rel: str, data: dict, *keys: str) -> None:
        for key in keys:
            if key not in data or data[key] in ("", None, [], {}):
                self.fail(rel, f"missing required key '{key}'")

    def path_exists(self, rel: str, value: str) -> None:
        if not (self.root / value.removeprefix("./")).exists():
            self.fail(rel, f"path does not exist: {value}")

    def run(self) -> list[str]:
        self.parse_all_json()
        self.check_claude()
        self.check_agent_plugins()
        self.check_codex()
        self.check_cursor()
        self.check_registry()
        self.check_versions_and_names()
        self.check_mcp_urls()
        self.check_skills()
        self.check_commands_and_rules()
        self.check_readme_links()
        self.check_text()
        return self.problems

    def parse_all_json(self) -> None:
        for path in sorted(self.root.rglob("*.json")):
            rel = path.relative_to(self.root).as_posix()
            try:
                self.json[rel] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                self.fail(rel, f"invalid JSON ({exc})")

    def check_claude(self) -> None:
        rel = ".claude-plugin/plugin.json"
        p = self.load(rel)
        self.require(rel, p, "name", "version", "description", "author")
        if p.get("name", "").startswith(("claude-", "anthropic-")):
            self.fail(rel, "name uses a reserved prefix")
        if "icon" in p:
            self.path_exists(rel, p["icon"])
        rel = ".claude-plugin/marketplace.json"
        m = self.load(rel)
        self.require(rel, m, "name", "owner", "plugins")
        if not isinstance(m.get("owner"), dict) or not m["owner"].get("name"):
            self.fail(rel, "owner.name is required")
        for i, entry in enumerate(m.get("plugins", [])):
            self.require(f"{rel} plugins[{i}]", entry, "name", "source")
            src = entry.get("source")
            if isinstance(src, str) and not (src.startswith("./") or src == "."):
                self.fail(rel, f"plugins[{i}].source must start with ./")
        rel = ".mcp.json"
        servers = self.load(rel).get("mcpServers", {})
        if set(servers) != {PLUGIN_NAME}:
            self.fail(rel, f"expected exactly one server named '{PLUGIN_NAME}'")
        for name, s in servers.items():
            if s.get("type") != "http":
                self.fail(rel, f"server '{name}' must use type 'http'")

    def check_agent_plugins(self) -> None:
        rel = "plugin.json"
        p = self.load(rel)
        self.require(rel, p, "$schema", "name", "version", "description")
        if p.get("$schema") != AGENT_PLUGINS_PLUGIN_SCHEMA:
            self.fail(rel, f"$schema must be {AGENT_PLUGINS_PLUGIN_SCHEMA}")
        extra = set(p) - AGENT_PLUGINS_TOP_KEYS
        if extra:
            self.fail(rel, f"keys not allowed by Agent Plugins 1.0 (put them under extensions): {sorted(extra)}")
        name = p.get("name", "")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,62}[a-z0-9])?", name) or "--" in name or ".." in name:
            self.fail(rel, "name breaks the Agent Plugins name rule")
        for mcp_rel in ("mcp.json", "submission/openai/mcp.json"):
            m = self.load(mcp_rel)
            if m.get("$schema") != AGENT_PLUGINS_MCP_SCHEMA:
                self.fail(mcp_rel, f"$schema must be {AGENT_PLUGINS_MCP_SCHEMA}")
            if set(m) != {"$schema", "mcpServers"}:
                self.fail(mcp_rel, "top level must hold only $schema and mcpServers")
            servers = m.get("mcpServers", {})
            if set(servers) != {PLUGIN_NAME}:
                self.fail(mcp_rel, f"expected exactly one server named '{PLUGIN_NAME}'")
            for sname, s in servers.items():
                if s.get("type") != "streamable-http":
                    self.fail(mcp_rel, f"server '{sname}' must use type 'streamable-http'")
                allowed = AGENT_PLUGINS_SERVER_KEYS | ({"extensions"} if mcp_rel.startswith("submission/") else set())
                extra = set(s) - allowed
                if extra:
                    self.fail(mcp_rel, f"server '{sname}' has keys the closed schema rejects: {sorted(extra)}")

    def check_codex(self) -> None:
        rel = "plugin.json"
        iface = self.load(rel).get("extensions", {}).get("com.openai", {}).get("interface", {})
        self.require(f"{rel} extensions.com.openai.interface", iface, "displayName", "shortDescription",
                     "longDescription", "developerName", "category", "websiteURL", "privacyPolicyURL",
                     "termsOfServiceURL", "logo")
        if len(iface.get("shortDescription", "")) > 30:
            self.fail(rel, "interface.shortDescription is over 30 characters")
        for key in ("logo", "composerIcon"):
            if key in iface:
                self.path_exists(rel, iface[key])
        rel = "submission/openai/mcp.json"
        server = self.load(rel).get("mcpServers", {}).get(PLUGIN_NAME, {})
        auth = server.get("extensions", {}).get("com.openai", {}).get("auth", {})
        self.require(f"{rel} auth", auth, "type", "authorizationUrl", "tokenUrl", "client")
        if auth.get("client", {}).get("mode") == "dcr" and not auth.get("registrationUrl"):
            self.fail(rel, "client.mode dcr needs registrationUrl")
        for key in ("authorizationUrl", "tokenUrl", "registrationUrl"):
            if key in auth and not auth[key].startswith("https://app.vouchlight.com/"):
                self.fail(rel, f"{key} must be on https://app.vouchlight.com/")
        rel = ".agents/plugins/marketplace.json"
        m = self.load(rel)
        self.require(rel, m, "name", "plugins")
        for i, entry in enumerate(m.get("plugins", [])):
            self.require(f"{rel} plugins[{i}]", entry, "name", "source", "policy", "category")

    def check_cursor(self) -> None:
        rel = ".cursor-plugin/plugin.json"
        p = self.load(rel)
        self.require(rel, p, "name", "description", "version")
        if "logo" in p:
            self.path_exists(rel, p["logo"])

    def check_registry(self) -> None:
        rel = "server.json"
        s = self.load(rel)
        self.require(rel, s, "$schema", "name", "description", "version", "remotes")
        if s.get("$schema") != REGISTRY_SCHEMA:
            self.fail(rel, f"$schema must be {REGISTRY_SCHEMA}")
        if s.get("name") != REGISTRY_NAME:
            self.fail(rel, f"name must be {REGISTRY_NAME} (reverse-DNS of vouchlight.com)")
        for r in s.get("remotes", []):
            if r.get("type") != "streamable-http":
                self.fail(rel, "remotes must use type streamable-http")

    def check_versions_and_names(self) -> None:
        versions = {}
        for rel in ("plugin.json", ".claude-plugin/plugin.json", ".cursor-plugin/plugin.json", "server.json"):
            data = self.json.get(rel)
            if isinstance(data, dict):
                versions[rel] = data.get("version")
                if rel != "server.json" and data.get("name") != PLUGIN_NAME:
                    self.fail(rel, f"name must be '{PLUGIN_NAME}'")
        for skill in sorted((self.root / "skills").glob("*/SKILL.md")):
            fm = frontmatter(skill.read_text(encoding="utf-8")) or {}
            match = re.search(r'version:\s*"?([^"\n]+)"?', fm.get("metadata", ""))
            if match:
                versions[skill.relative_to(self.root).as_posix()] = match.group(1).strip()
        if len(set(versions.values())) > 1:
            self.fail("versions", f"do not match: {versions}")
        for rel in (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json"):
            names = [e.get("name") for e in self.load(rel).get("plugins", [])]
            if PLUGIN_NAME not in names:
                self.fail(rel, f"does not list the '{PLUGIN_NAME}' plugin")

    def check_mcp_urls(self) -> None:
        urls: dict[str, str] = {}
        for rel in (".mcp.json", "mcp.json", "submission/openai/mcp.json"):
            for name, s in self.load(rel).get("mcpServers", {}).items():
                urls[f"{rel}:{name}"] = s.get("url")
        for i, r in enumerate(self.load("server.json").get("remotes", [])):
            urls[f"server.json:remotes[{i}]"] = r.get("url")
        for where, url in urls.items():
            if url != MCP_URL:
                self.fail(where, f"MCP URL is {url!r}, expected {MCP_URL}")
        for rel in ("README.md", "AGENTS.md"):
            path = self.root / rel
            if not path.exists():
                self.fail(rel, "missing")
                continue
            text = path.read_text(encoding="utf-8")
            if MCP_URL not in text:
                self.fail(rel, f"does not mention {MCP_URL}")
            for other in set(re.findall(r"https://[a-z0-9.-]*vouchlight\.com/mcp\b[^\s`\"')]*", text)):
                if other != MCP_URL:
                    self.fail(rel, f"mentions a different MCP URL: {other}")

    def check_skills(self) -> None:
        skills = sorted((self.root / "skills").glob("*/SKILL.md"))
        if not skills:
            self.fail("skills", "no skills found")
        for path in skills:
            rel = path.relative_to(self.root).as_posix()
            fm = frontmatter(path.read_text(encoding="utf-8"))
            if fm is None:
                self.fail(rel, "missing YAML frontmatter")
                continue
            name, desc = fm.get("name", ""), fm.get("description", "")
            if not SKILL_NAME_RE.fullmatch(name) or len(name) > 64:
                self.fail(rel, f"invalid skill name {name!r}")
            if name != path.parent.name:
                self.fail(rel, "name must match its directory")
            if not desc or len(desc) > 1024:
                self.fail(rel, "description must be 1 to 1024 characters")
            if len(fm.get("compatibility", "")) > 500:
                self.fail(rel, "compatibility is over 500 characters")

    def check_commands_and_rules(self) -> None:
        for path in sorted((self.root / "commands").glob("*.md")):
            fm = frontmatter(path.read_text(encoding="utf-8"))
            if not fm or not fm.get("description"):
                self.fail(path.relative_to(self.root).as_posix(), "command needs a description in frontmatter")
        for name in ("audit", "fix", "verify"):
            if not (self.root / "commands" / f"{name}.md").exists():
                self.fail("commands", f"missing {name}.md")
        for path in sorted((self.root / "rules").glob("*.mdc")):
            fm = frontmatter(path.read_text(encoding="utf-8"))
            rel = path.relative_to(self.root).as_posix()
            if not fm or not fm.get("description") or fm.get("alwaysApply") not in ("true", "false"):
                self.fail(rel, "rule needs description and alwaysApply (true or false) in frontmatter")

    def check_readme_links(self) -> None:
        path = self.root / "README.md"
        if not path.exists():
            return
        text = path.read_text(encoding="utf-8")
        for label, link in (("VS Code install link", vscode_install_link()),
                            ("VS Code web link", vscode_web_link()),
                            ("Cursor deeplink", cursor_install_link())):
            if link not in text:
                self.fail("README.md", f"{label} is missing or out of date; expected {link}")

    def check_text(self) -> None:
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.suffix not in TEXT_SUFFIXES and path.name != "LICENSE":
                continue
            rel = path.relative_to(self.root).as_posix()
            text = path.read_text(encoding="utf-8")
            for char, label in FORBIDDEN_CHARS.items():
                if char in text:
                    self.fail(rel, f"contains an {label}")
            if re.search(r"Bearer\s+(?!\$|<)[A-Za-z0-9_\-]{20,}", text):
                self.fail(rel, "looks like it contains a literal bearer token")


def validate(root: Path | str) -> list[str]:
    return Checker(Path(root)).run()


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    problems = validate(root)
    for p in problems:
        print(f"FAIL {p}")
    if problems:
        return 1
    print(f"OK: {root} is valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
