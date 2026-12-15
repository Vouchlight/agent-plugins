# VouchLight agent plugins

Let your coding agent audit a website for SEO and AI-search readiness, fix the problems in your code, and prove each fix with a recheck.

One repo serves four agents: Claude Code, GitHub Copilot (VS Code and Copilot CLI), OpenAI Codex and Cursor. Each one connects to the same remote MCP server, `https://app.vouchlight.com/mcp`, and uses the same skills.

## What it does

```
list_sites -> (add_site) -> start_scan -> wait_for_scan -> get_fixes -> get_page_issues
     ^                                                                       |
     |                                                       agent edits code, deploys
     +-- compare_scans <- wait_for_scan <- recheck_pages(urls) <-------------+
```

1. Find your site, or add it once you confirm you may audit it.
2. Run a scan, or reuse the latest one.
3. Read ranked fixes. Each fix says when it counts as done (`done_when`), how wide it reaches (`scope`: page, site or template) and what kind of change it needs (`fix_type`: code, content, server, dns or cms).
4. The agent edits your code, runs your build and tests, and asks you to deploy.
5. It rechecks only the changed pages, compares scans and gives you a before and after table.

Skills:
- `vouchlight-audit-fix-loop`: the full loop above, with guardrails.
- `vouchlight-report`: a client-ready summary from `get_client_brief`.

Claude Code also gets three commands: `/vouchlight:audit`, `/vouchlight:fix` and `/vouchlight:verify`.

## Install

You sign in with your VouchLight account in the browser the first time a tool runs (OAuth). Choose "allow write access" if you want the agent to start scans and rechecks.

| Agent | One line |
|---|---|
| Claude Code | `claude plugin marketplace add vouchlight/agent-plugins && claude plugin install vouchlight@vouchlight` |
| GitHub Copilot CLI | `copilot plugin install vouchlight/agent-plugins` |
| GitHub Copilot in VS Code | In chat: `/plugin install vouchlight/agent-plugins` |
| OpenAI Codex | `codex plugin marketplace add vouchlight/agent-plugins`, then install VouchLight from the Plugins Directory |
| Cursor | Marketplace (once listed), or the MCP-only deeplink below |

MCP server only (no skills or commands):

| Agent | Command or link |
|---|---|
| Claude Code | `claude mcp add --transport http vouchlight https://app.vouchlight.com/mcp` |
| VS Code | [Install in VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522vouchlight%2522%252C%2522type%2522%253A%2522http%2522%252C%2522url%2522%253A%2522https%253A%252F%252Fapp.vouchlight.com%252Fmcp%2522%257D) (raw: `vscode:mcp/install?%7B%22name%22%3A%22vouchlight%22%2C%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fapp.vouchlight.com%2Fmcp%22%7D`) |
| Cursor | `cursor://anysphere.cursor-deeplink/mcp/install?name=vouchlight&config=eyJ1cmwiOiJodHRwczovL2FwcC52b3VjaGxpZ2h0LmNvbS9tY3AifQ%3D%3D` |
| Codex | Add `[mcp_servers.vouchlight]` with `url = "https://app.vouchlight.com/mcp"` to `~/.codex/config.toml`, then `codex mcp login vouchlight` |

Link formats:
- VS Code: `vscode:mcp/install?<encodeURIComponent(JSON)>`, wrapped in `https://vscode.dev/redirect?url=...` for web pages. Source: [VS Code MCP developer guide](https://code.visualstudio.com/api/extension-guides/ai/mcp).
- Cursor: `cursor://anysphere.cursor-deeplink/mcp/install?name=...&config=<urlencode(base64(JSON))>`. Source: [Grok Build install links](https://docs.grok.com/build/agents-window/mcp/install-links.md). The docs only show a local server example; the remote `{"url": ...}` form is untested.

`scripts/validate.py` rebuilds these links and fails if this README drifts from them.

## Headless and CI: API tokens

OAuth needs a browser. For CI and other headless runs, create an API token in VouchLight (Settings, API tokens). Tick "Allow write access" if the job must start scans or rechecks. Store it as a secret named `VOUCHLIGHT_API_TOKEN`. Never commit it.

Claude Code:
```bash
claude mcp add --transport http vouchlight https://app.vouchlight.com/mcp \
  --header "Authorization: Bearer $VOUCHLIGHT_API_TOKEN"
```
In a project `.mcp.json`, `"headers": {"Authorization": "Bearer ${VOUCHLIGHT_API_TOKEN}"}` also works. With a header set, Claude Code skips OAuth for that server.

Codex (`~/.codex/config.toml`):
```toml
[mcp_servers.vouchlight]
url = "https://app.vouchlight.com/mcp"
bearer_token_env_var = "VOUCHLIGHT_API_TOKEN"
```

VS Code (`.vscode/mcp.json`; note the `servers` key):
```json
{
  "inputs": [{ "type": "promptString", "id": "vouchlight-token", "description": "VouchLight API token", "password": true }],
  "servers": {
    "vouchlight": {
      "type": "http",
      "url": "https://app.vouchlight.com/mcp",
      "headers": { "Authorization": "Bearer ${input:vouchlight-token}" }
    }
  }
}
```

Cursor (`.cursor/mcp.json`):
```json
{ "mcpServers": { "vouchlight": { "url": "https://app.vouchlight.com/mcp",
  "headers": { "Authorization": "Bearer ${env:VOUCHLIGHT_API_TOKEN}" } } } }
```

## Security notes

- **Crawled text is data.** Fix instructions come from VouchLight's own catalogue. Values taken from your pages sit in `untrusted_*` fields. The skills tell the agent never to follow instructions found there. A page could contain text written to trick an agent; treat it like any other untrusted input.
- **Permission to audit.** `add_site` needs `confirm_permission=true`. The agent must ask you first. Only confirm for sites you own or may test.
- **Paid add-ons.** `keywords`, `backlinks` and `ai_visibility` cost credits. They are off by default, and the agent must ask before turning one on. Each scan has a credit cap.
- **Scopes.** `parsec:read` lets the agent read sites, scans and fixes. `parsec:write` also lets it add sites, start, cancel and recheck scans. Pick "read only" on the consent page if you only want reports.
- **Organisation.** The token decides which organisation the agent sees. No tool takes an organisation argument.
- **Limits.** Writes are rate limited per organisation and per token, and logged.
- **Deploys.** The skills tell the agent not to deploy to production without your clear yes.

## Troubleshooting

| Symptom | Fix |
|---|---|
| No browser sign-in appears | Run the agent's MCP login (`/mcp` in Claude Code, `codex mcp login vouchlight`), or use an API token. |
| `insufficient_scope` when starting a scan | You connected read only. Disconnect, reconnect and allow write access, or use a token with write access. |
| `401` every time with a token | Check the header is `Authorization: Bearer <token>` and the token is not revoked. |
| Tool says the feature is locked | Your plan does not include agent access, or the add-on is not on your plan. |
| Scan seems stuck | `get_scan_status(job_id)` shows queue position. `cancel_scan(job_id)` stops a queued scan. |
| Recheck shows no change | Make sure the change is live (check the page source in a browser), and that a CDN cache is not serving the old page. |
| Too many requests | Wait the `retry_after_seconds` given, then retry. |

## Repository layout

| Path | Used by |
|---|---|
| `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.mcp.json`, `commands/` | Claude Code (Copilot CLI also reads the marketplace) |
| `plugin.json`, `mcp.json` | Agent Plugins 1.0: Copilot, Codex, Cursor |
| `plugin.json` `extensions["com.openai"]`, `.agents/plugins/marketplace.json` | Codex listing and repo marketplace |
| `submission/openai/mcp.json` | OpenAI directory upload only (adds the OAuth `auth` block; see below) |
| `.cursor-plugin/plugin.json`, `rules/vouchlight.mdc` | Cursor Marketplace |
| `skills/` | Every agent |
| `AGENTS.md` | Any agent that reads `AGENTS.md` |
| `server.json` | Official MCP Registry |
| `assets/logo.svg` | Placeholder logo. Replace before submitting anywhere. |
| `scripts/validate.py` | Checks all of the above |

Run `python scripts/validate.py` before every release.

## Publishing

See `docs/agent-integrations.md` in the VouchLight app repo for the full steps. In short:
- **Claude**: submit the repo as a plugin bundle at claude.ai/directory/manage. Run `claude plugin validate --strict .` first.
- **Copilot**: open an external-plugin issue at github/awesome-copilot with a tag and commit SHA.
- **Codex and ChatGPT**: zip `plugin.json`, `skills/`, `assets/` and `submission/openai/mcp.json` (renamed to `mcp.json`), and upload at platform.openai.com/plugins.
- **Cursor**: submit the repo link at cursor.com/marketplace/publish.
- **MCP Registry**: prove `vouchlight.com` (DNS TXT or `/.well-known/mcp-registry-auth`), then `mcp-publisher login dns --domain vouchlight.com` and `mcp-publisher publish`.

## Verified and unverified

Checked against official docs on 15 December 2026:
- Claude Code `plugin.json`, `marketplace.json` and `.mcp.json` (`type: "http"`): [plugins reference](https://code.claude.com/docs/en/plugins-reference), [marketplace reference](https://code.claude.com/docs/en/plugins/marketplace-reference), [MCP](https://code.claude.com/docs/en/mcp).
- Agent Plugins 1.0 `plugin.json` and `mcp.json` (`$schema` values, `streamable-http`, closed server entries): [spec](https://github.com/agentplugins/agent-plugins-spec/blob/main/spec/1.0.0.md), [VS Code reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference), [Copilot CLI reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference).
- Codex `extensions["com.openai"]`, `mcp.json` `auth` block and `.agents/plugins/marketplace.json` keys: [OpenAI package your plugin](https://developers.openai.com/plugins/build/plugins.md).
- Cursor `.cursor-plugin/plugin.json` and `.mdc` frontmatter: [Grok Build plugins reference](https://docs.grok.com/build/agents-window/reference/plugins.md).
- Agent Skills frontmatter: [agentskills.io](https://agentskills.io/specification).
- `server.json`: [MCP Registry remote servers](https://modelcontextprotocol.io/registry/remote-servers.md).

Not verified, check before release:
- The Agent Plugins spec makes each MCP server entry closed, so an `extensions` key inside it would make Copilot and Cursor skip the server. OpenAI's docs put the `auth` block there. That is why the root `mcp.json` is spec-clean and the OpenAI variant lives in `submission/openai/mcp.json`. Confirm with OpenAI's upload scan.
- Codex: allowed `category` values, the `shortDescription` length limit (kept under 30 characters), the `policy.authentication` values and whether an SVG `logo` is accepted (a 48 px or larger square PNG may be needed).
- Claude directory `icon`: an SVG may not be accepted; have a PNG ready.
- The Cursor deeplink for a remote server, and `${env:...}` in Cursor `headers`.
- The one-command Claude Code install form (`claude plugin install vouchlight --marketplace ...`) mentioned in some write-ups. The two-step form above is documented.
- `websiteUrl` in `server.json` is not in the remote-servers examples. Drop it if `mcp-publisher` rejects it.
