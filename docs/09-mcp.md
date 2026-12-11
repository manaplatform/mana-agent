# MCP Interoperability

Mana-Agent can consume tools and resources from Model Context Protocol servers,
and can expose its own repository tools through MCP.

## Configure external servers

In Desktop, open **Settings → Integrations → MCP Servers**. Add a Stdio,
Streamable HTTP, or SSE server. Save the definition, then review the launch
command or endpoint before enabling it. **Test connection** verifies a
handshake and lists the tools the server reports. Reconnect and refresh repeat
discovery for that server. The timestamp records the last completed handshake.

Desktop imports supported Codex TOML, Claude Desktop JSON, Cursor JSON, and
native Mana definitions. Every imported server starts disabled. An unsupported
execution setting such as a custom working directory stops the import. Exports
include public launch settings and reference names. Supply the referenced
credentials and any omitted legacy values on the destination machine.

Create `~/.mana/mcp.toml` (or set `MANA_MCP_CONFIG_PATH`):

    [[servers]]
    id = "filesystem"
    transport = "stdio"
    command = "npx"
    args = ["-y", "@modelcontextprotocol/server-filesystem", "/workspace"]

Imported tools are namespaced as `mcp.<server_id>.<tool_name>`. Use
`enabled = false` to exclude a server from routing, discovery, and execution.
Older definitions default to enabled. Discovery reports per-server failures
and continues to surface tools from healthy providers. After changing a server,
review any pending tool action again so it binds to the current server.
Approvals saved before server revisions were recorded also need a fresh review.

Approved MCP results surface in chat as readable text when the provider returns
content blocks (for example Context7 documentation or library lists). The
message is labeled **Documentation** for doc-oriented operations such as
`query-docs` / `resolve-library-id`, still marked as untrusted provider data.
Non-text envelopes fall back to compact JSON. Presentation never invents
content or substitutes a local answer when the provider fails.

Manage a bearer token in Desktop under **Settings → Integrations → API Tokens**.
From the CLI, run `mana-agent mcp token-set`, select a server, and enter the
hidden value. New writes use the OS credential store. Existing
`~/.mana/mcp_secrets.toml` values remain readable until replaced or removed.
A configured `token_env` takes precedence over a managed bearer token.
Desktop stores new literal environment and header values in the OS credential
store. For externally supplied values, use `env_refs` or `header_refs` with
`env://NAME`, or supply a named `mana-secret://external.NAME` reference. Use
HTTPS for credential-bearing remote connections. Loopback fixtures can use HTTP.

For the configured `context7` stdio provider, `mcp token-set context7` is passed
to the subprocess as `CONTEXT7_API_KEY`, as required by Context7.

If local stdio Context7 is blocked or times out, switch the same configured
provider to its hosted Streamable HTTP endpoint:

    mana-agent mcp add context7 --replace --transport streamable_http --url https://mcp.context7.com/mcp

For one chat session, repeat `--mcp-server-json` with a JSON server definition.
Legacy `sse` is supported only when explicitly selected.

### Regression coverage

`save_mcp_server()` previously serialized arguments and headers but dropped
the environment table during a save or replacement. The shared writer now
preserves the full definition and unrelated records under a file lock. **Do
not reintroduce** a partial field-by-field serializer or probe an imported
server before review and enablement. Verify round-trips and all transports with
`venv/bin/python -m pytest -q tests/test_mcp.py tests/runtime/test_desktop_integrations.py`.

## Serve Mana-Agent

    export MANA_MCP_SERVER_TOKEN='choose-a-long-random-token'
    mana-agent mcp serve --root-dir /path/to/repository

The Streamable HTTP endpoint is `http://127.0.0.1:8765/mcp` and requires a bearer
token. Use `--transport stdio` for local-process integration. Calls run through
Mana-Agent's existing path, document, shell, and Git safeguards.
