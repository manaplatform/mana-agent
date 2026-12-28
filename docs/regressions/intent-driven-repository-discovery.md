# Intent-driven repository discovery

## Symptom and cause

A localized request such as “Add sudo support to command execution” made the
agent inspect unrelated components before editing. Some of that work happened
even if the model selected the right files:

- The AskAgent search binding first called the compatibility index service.
  That service now searches live files and did not receive the selected glob or
  paths. It searched each configured index, then fell through to a second
  search if it found nothing. Directory mode also searched every index before
  invoking the tool loop. The classic repository routes sent the full question
  to separate whole-checkout search functions.
- The legacy coding queue synthesized a repository search from the complete
  request. Repository tools walked the checkout before applying literal
  directory prefixes. AST tools had no file scope, and a batch of text
  queries read the same candidates repeatedly.
- Coding turns automatically prepended the last project analysis, whether or
  not it was relevant or current. A prompt builder also selected complete skill
  bodies by keyword. Separately, ToolRunner took before-and-after file snapshots
  for commands already recognized as strictly read-only. Earlier tests
  observed the public tool result, so they could pass without seeing these
  extra filesystem operations.

## Corrected behavior

The routing or coding model supplies a focused operation as part of its
existing decision. A known file can go straight to a read. Searches use
repository-relative files/directories or a targeted glob. A literal directory
prefix prunes the traversal itself; a distinctive filename glob can enumerate
names if the owning directory is unknown, but opens only matching files.
A plain directory listing only visits the immediate children. Text and symbol
searches and grouped searches share the same scope checks. Batch text queries
with the same roots share enumeration and source reads.

Unrestricted search requires a model-selected reason grounded in an explicit
audit, architecture-wide impact, systemic evidence, or a gap narrower searches
could not resolve. Plan and Debug enforce progression by checking evidence
references, except when the initial decision explicitly identifies an audit or
architecture-wide request. A miss is an observation for the existing model
loop; the tool never widens the search by itself. Scoped legacy work orders
enforce their parent's repository boundary before transport.

Main delegates technical inspection to Coding. ToolRunner receives the selected
operation and enforces its scope; it does not choose additional operations. The
native coding runner reuses exact operations over named files within the bound
task and checkout while their file versions are unchanged. Directory results
remain observations in the active conversation; they are not put in a reusable
cache without a complete version. Known paths and scoped evidence can be passed
through the existing queue without another general search.

Ordinary turns do not load saved project analysis. The explicit analysis command
still builds reports. Repository rules remain available, and skill bodies are
loaded by selection rather than task-text matching. Internal Coding and Plan /
Debug support bounded line reads. Commands classified as strictly read-only skip
mutation snapshots; potentially mutating commands still use the existing
observation, approval, lock and receipt paths. TaskBoard and Execution
Supervisor keep their existing roles. External Codex continues to own its inner
tool loop; Mana no longer prepends unrelated project analysis to the handoff.

## Investigation scope correction in Plan and Debug

A correctly shaped inspection decision could still block the task with
`Investigation expansion requires observed evidence from the narrower scope`.
In the reported incident, the persisted investigation had three level-1
observations. An ordinary next operation could use level 2 with a valid
citation. The rejected selection's level and IDs were unavailable. The prompt
described broadening generally, while the gateway checked the next-level and
citation rules only after inference. The prompt also showed detailed results
for only the most recent 12 observations, so an older observation at the
highest level could be absent.

The native investigator starts with the highest observed level, the next
permitted level, and the IDs and levels of saved observations. New tool
results include an evidence ID and level. The tool session validates every
batch against the evidence available before that response. Invalid selections
stop before dispatch and identify skipped levels, missing or unknown IDs, or
missing citations at the highest observed level.

## Starting an investigation without a file path

An AUTO, DEBUG, or PLAN investigation could stop with
`decision: Select relevant relative files/directories in paths` when the
model selected a search without paths or used a broad glob at level 1. The
native tool schema advertised `**/*` as the default. It did not explain that
the validator treats it as repository-wide when paths are absent. The exact
arguments from the reported failure were unavailable.

The main model is asked to preserve relevant diagnostic text, symbols, and
locations in its investigation handoff. When no location is available, the
investigator can choose `ls` at level 1 to see immediate directories, then
choose a scoped search. The tool schema describes valid paths and targeted
globs without advertising a broad default. Repository-wide discovery uses
level 4 and a reason under the existing audit and evidence rules. Invalid
selections name the rejected tool and stop before any call in that batch runs.

## Relative paths in investigation listings

`list_files` could stop an investigation with a canonical-path error before
the discovery tool ran. The evidence model validated the spelling first, so
it rejected forms such as `./src/` that the discovery tool already
normalized. A root path such as `.` also failed. The reported error did not
identify the rejected path or its position.

The evidence model and discovery tools now use the same normalization for
literal discovery paths. Validation errors identify the offending path index
without printing its value. Normalized paths are used for execution and
duplicate detection. An explicit `list_files` path of `.` lists immediate
files and filters protected names and symlinks. Recursion requires a narrower
directory, a targeted glob, or an authorized repository-wide selection.
Absolute paths, parent traversal, and protected evidence targets fail
validation before dispatch.

## Default scope for file listings

An investigator could still hit `Supply literal paths or a targeted glob`
when calling `list_files` without paths or with an extension-only glob.
The shared scope validator treated a shallow file listing like a recursive
content search. The reported error did not include the tool arguments.

`list_files` now defaults to the same shallow scope as an explicit `.`
path when the selection has no paths, targeted glob, or repository-wide
reason. A broad glob such as `**/*.py` filters top-level files within that
scope. Both forms of the same shallow selection use the same evidence
fingerprint. A level-4 listing with a reason can recurse when authorized by
the existing scope checks. Text and symbol search still require a scoped
selection or authorized expansion.

## Do not reintroduce

- Never map the whole request to a source search or run a compatibility index
  search before honoring model-selected paths.
- Never reset a delegated task's discovery scope, or start a full tree walk for
  a scoped glob. A failed search may inform a separate model decision.
- Never treat cached observations or a search rationale as write permission.
  Reuse file evidence only in its permitted checkout and at its observed version.
- Never collect mutation snapshots around a strictly read-only Git inspection
  solely because it uses the command transport. Scoped `rg`/`grep` exits still
  snapshot the checkout so invalid patterns, no-match exits, and unexpected
  writes can settle.
- Never hide the scope ceiling and evidence IDs from the decision model or
  invent observations to satisfy an expansion gate.
- Never present a recursive checkout glob as the default for a scoped search.
  Keep initial layout discovery shallow and explicitly selected by the model.
- Never turn a dot path into a recursive checkout walk. Normalize discovery
  arguments before checking their scope or comparing them for duplicates.
- Never require repository-wide scope to list only top-level files. A broad
  filter alone does not authorize recursive traversal.
- Never reject a documented discovery `path` alias at ToolRunner admission.
  Normalize `path` to the registered `paths` array before schema checks.
- Never register a repository or walk the checkout from coverage ingest on a
  localized read. Ingest only from a hub that already exists.

## Localized reads walked the checkout during coverage ingest

A known-path `read_file` and the sudo discovery fixture recorded extra root
walks `['.', '.', '.']`. Each admitted read ingested coverage through
`hub_for()`, and the first hub registration scanned the repository for
language, framework, and component signals. The selected file was still read,
but the walk violated localized discovery.

Coverage ingest now uses an existing hub only. A localized read does not
create a hub or register the worktree.

User-owned verification:

```bash
python -m pytest -q tests/test_intent_driven_discovery.py -k 'localized_read or sudo_feature'
```

## Verification

Run from the repository root in the development environment:

    python -m pytest -q tests/test_intent_driven_discovery.py tests/test_ask_agent.py tests/test_ask_service.py tests/test_ask_entry_router.py tests/gateway/test_debug_plan_mode_contract.py

The sudo fixture uses scripted tool selections and instruments actual file
opens and directory walks. A replay against the Mana-Agent checkout opened only
the shell executor, transactional action policy, and shell executor tests. It
did not walk the repository root. The replay does not implement sudo support
or call a live model. For interactive acceptance, submit the example in a disposable checkout,
inspect the execution trace, and stop before applying any proposed sudo change.

For repository investigation scope, run

    venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_batch or unjustified_expansion or repository_audit'

The fixtures cover rejection before a broader tool runs, resume with saved
observations, and the explicit audit path. The agent did not run these tests
or make a live provider call.

For an error report without a location, run

    venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'no_reported_location or investigation_batch_rejects or investigation_tool_schema or repository_audit'

The fixtures cover searching a directory selected from the listing, rejecting
unscoped selections before any batch dispatch, and preserving authorized
audits. These checks and live-provider behavior are unverified.

For relative investigation paths, run

    venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'investigation_list_files or investigation_batch_rejects or repository_audit or investigation_tool_schema'

The fixtures cover explicit and default shallow listings, broad filters,
normalized paths, duplicate aliases, invalid selections, and authorized
recursive listings. Test execution and live provider verification remain
pending.
