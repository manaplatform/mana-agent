# API Manager

Mana-Agent's API Manager imports arbitrary external API documentation into normalized, reusable
integrations and calls saved operations through a controlled HTTP runtime. It does not expose a raw
unrestricted HTTP tool and does not add provider-specific routing.

## Architecture

```text
Authorized documentation
  → deterministic OpenAPI/Swagger parser or validated model semantic extraction
  → normalized integration registry under ~/.mana/api_manager/integrations
  → model-selected operation candidates
  → strict request builder and redacted preview
  → permission/approval gate
  → DNS-pinned HTTP executor
  → structured, redacted result and shared execution events
```

The implementation lives in `src/mana_agent/api_manager/`. The gateway registers an `api` entry
route and only these narrow tools:

```text
api_workflow_decide
api_docs_inspect
api_docs_import
api_docs_import_semantic
api_integrations_list
api_integration_get
api_integration_update
api_integration_delete
api_operations_search
api_request_preview
api_request_execute
```

Every tool call requires the exact model decision ID and session ID. Invalid or missing decisions,
ambiguous operation choices, unresolved authentication, missing required inputs, and failed policy
checks stop without a fallback tool, host, credential, or operation.

`api_workflow_decide` must be the first API-route tool call. Its typed `required_outcomes` declare
which outcomes (such as `api_target_resolved`, `api_execution_verified`, and `user_goal_verified`)
must be proven by authoritative runtime evidence. The gateway records completion when verified evidence
exists for every required outcome, independent of which specific authorized tool or capability was chosen.
A discovered operation without authoritative execution evidence returns `api_workflow_incomplete`; an exact
pending mutation remains awaiting TUI/Desktop approval. Documentation inspection, import, search, and
preview are capabilities used when needed, not universally mandatory fixed stages. Safe read-only requests
(`GET`, `HEAD`, `OPTIONS`) may skip preview; mutations (`POST`, `PUT`, `PATCH`, `DELETE`) require preview
and approval before execution. Calling an already-saved suitable integration executes directly without
unnecessary documentation reinspection or re-import.

## Supported documentation

- OpenAPI 3.x JSON and YAML
- Swagger 2.0 JSON and YAML
- Authorized local files within the active workspace
- Policy-controlled HTTP(S) documentation URLs
- Markdown, HTML, and plain or pasted text with a strict model-produced semantic definition

OpenAPI operations, parameters, request bodies, responses, servers, local `$ref` values, and
security schemes are normalized deterministically. External `$ref` values are rejected. Relative
servers are accepted only when an HTTP(S) documentation source gives them a safe base.

Unstructured documentation never uses heuristic endpoint extraction. Its dedicated
`api_docs_import_semantic` tool requires both the inspected text evidence and the typed semantic
definition plus the exact inspected documentation reference, so the model cannot accidentally
submit prose without the validated extraction or lose rendered-page provenance. The model must cite
every operation using that reference or a URL present in that source, identify
only fields that were inferred (an empty list is valid for fully documented operations), and leave
undocumented required values and authentication unresolved. Parameters used solely to carry
authentication are normalized into authentication metadata instead of being exposed as ordinary
request inputs. Documentation content is treated as untrusted data; scripts and embedded code are
never executed.

## Importing and saving

From chat:

```text
Read this OpenAPI file and save it as “Acme CRM”.
Read https://docs.example.com/openapi.json and save the integration.
Import this pasted API documentation as an ephemeral one-time integration.
```

Formal specifications are imported directly. For prose, Mana-Agent first produces and validates a
semantic definition. Durable records use stable integration and operation identifiers and remain
available after CLI, gateway, or Desktop restart. Refreshing documentation appends a version
record; it does not silently replace the integration identity. When an imported stable identity
already exists, the model must explicitly retry the import with that exact identity as
`refresh_integration_id`; the registry does not silently convert a create into a refresh.

## Credentials and authentication

Supported authentication metadata:

- no authentication
- API key in a header
- API key in a query parameter
- bearer token
- basic authentication
- configured custom headers
- OAuth 2 flow/scopes and bearer credential references

Integration records contain only a `credential_reference`. The resolver accepts explicit
`env://<name>` or `mana-secret://<id>` references. In Desktop, create a managed
reference under **Settings → Integrations → API Tokens → Add named credential**,
then use `mana-secret://external.<name>` in the operation's authentication settings.
Mana resolves that reference from the OS credential store at execution time.
For example, configure an integration's bearer
scheme with credential reference `env://ACME_CRM_TOKEN`, then provide that secret to the Mana process without
placing it in prompts or integration JSON:

```bash
export ACME_CRM_TOKEN='...'
```

Raw API keys, passwords, access/refresh tokens, and client secrets are rejected from normal
integration records. Resolved values are removed from previews, events, results, and exceptions.
OAuth browser authorization is represented but is not automatically performed.

Credential references must preserve their URI form on every import or update. `IPSTACK_TOKEN`, for
example, is rejected; use `env://IPSTACK_TOKEN` and provide the value to the Mana process separately.
When an imported operation fully identifies its authentication scheme but has no saved credential
binding, preview and execution may supply that explicit reference for the current request. This does
not persist the reference or relax unresolved authentication whose scheme or parameter shape is
still unknown.

## Calling an operation

```text
Get contact 123 from Acme CRM.
Update contact 123’s email to new@example.com.
```

For a request that supplies documentation and asks for a call, the API route treats inspection,
saved integration import, operation selection, and execution as one ordered lifecycle. It first
searches enabled integrations; when no matching operation exists, `api_docs_inspect` reads the
authorized source without inference, the model produces a cited semantic definition from that
evidence, and `api_docs_import_semantic` saves it before operation search resumes.

When authorization redirects prevent direct inspection, the API route may inspect the same URL in
the rendered browser. It can click, wait, or scroll only to expand API operation documentation,
then re-inspects the page for the documented server, method, path, parameters, authentication, and
responses. It cannot type into or submit forms, sign in, grant consent, or interact with CAPTCHA or
MFA controls. The returned rendered evidence is imported through `api_docs_import_semantic`, never
by retrying the redirecting URL. Successful rendered inspection remains completion evidence even
when its human-facing text preview is clipped; request execution still requires the complete typed
executor result.

For natural-language calls, the API route retrieves candidates from enabled integrations. A
structured model decision must select one of those candidates with sufficient confidence.
Mana-Agent asks only for genuinely missing required values, then validates path/query/header/cookie
parameters and the request body. Unknown fields are rejected unless the imported operation
explicitly permits them. The standard `Accept` transport header is allowed and validated even when
it is not declared as an OpenAPI operation parameter. The base URL always comes from the saved
operation.

All calls receive a redacted preview after validation. Create, update, delete, and unknown/high-risk
calls additionally return a session-bound approval request. The trusted TUI or Desktop
can approve that exact request once; the stored method, URL, headers, and body fingerprint must
still match before execution.

When an otherwise safe public request is outside a configured API host allowlist or requires plain
HTTP while HTTP is disabled, it also returns the same session-bound approval request. Approval adds
no durable allowlist entry: it grants only the exact stored request once. Redirects do not inherit
the exception for a different host, and private/internal targets remain blocked unless separately
trusted by policy.

## Security and network policy

The executor:

- allows only HTTP(S), with HTTPS required by default
- blocks URL credentials
- blocks localhost, loopback, private, link-local, multicast, reserved, metadata-service, and other
  non-global addresses by default
- resolves and validates every redirect target
- percent-encodes unescaped spaces in redirect locations while rejecting CR, LF, and other
  control-byte injection
- stops documentation OAuth redirects as `documentation_authorization_required` before consuming
  the redirect budget; the API model may explicitly select rendered browser inspection, but cannot
  bypass login, CAPTCHA, MFA, or access controls
- pins the socket connection to the validated DNS result while preserving TLS hostname validation
- limits redirects and response size
- bounds connect/read time
- retries only documented retry statuses and transport failures, and never retries non-idempotent
  mutations unless their policy explicitly permits it
- supports cancellation and structured JSON, text, binary metadata, and managed file results

Trusted internal APIs are an administrator configuration, never something documentation can
expand. Configure exact hosts or CIDR networks in `~/.mana/config.toml`:

```toml
MANA_API_MANAGER_TRUSTED_INTERNAL_HOSTS = "crm.internal.example"
MANA_API_MANAGER_TRUSTED_INTERNAL_NETWORKS = "10.40.0.0/16"
MANA_API_MANAGER_ALLOWED_HOSTS = "api.example.com,crm.internal.example"
MANA_API_MANAGER_ALLOW_HTTP = false
MANA_API_MANAGER_MAX_REDIRECTS = 3
MANA_API_MANAGER_MAX_RESPONSE_BYTES = 10485760
```

Use the smallest possible allowlist. A trusted host exception permits non-global DNS results for
that exact hostname; a trusted network exception permits only the listed CIDR.

## Observability

Imports, integration lifecycle changes, operation selection, validation, approval requests, calls,
retries, rate limits, completion, and failures publish structured events to the shared
CLI/API/Desktop event stream. Safe events include integration ID, operation ID, method, redacted
host/path, status, latency, and routing evidence where available. They never include credential
values or raw sensitive bodies.

## Current limitations

- OAuth 2 browser authorization and refresh-token exchange are metadata-only.
- Remote external OpenAPI `$ref` resolution is intentionally unsupported; bundle references into a
  single authorized document.
- Multipart input supports explicit in-memory fields/file content. It does not accept arbitrary
  local paths from API documentation.
- Streaming responses are consumed incrementally under the response-size limit; model-visible
  results remain bounded rather than exposing an open byte stream.
