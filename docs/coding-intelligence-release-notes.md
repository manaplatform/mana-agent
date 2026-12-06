# Mana-Agent v0.18.0 — Coding Intelligence

Draft for Core and standalone TUI 0.18.0 and Desktop 0.2.0.

## Adaptive coding

Native Internal Coding chooses the next useful investigation, edit, check, or
repair within a supervised assignment. AUTO and DEBUG can move directly
between those actions. PLAN retains review of the exact revision before it
can apply changes. The same runtime records progress, recovers from rejected
operations, and resumes exact approvals.

## Repository and working context

Use Python AST navigation, optional Tree-sitter grammars for supported
languages, and optional language servers in a bounded Docker source
snapshot. Scoped search, symbol ranges, qualified names, and artifact
retrieval let the model request relevant detail. Source versions and
provider continuation remain bound to the observations used for a decision.
The gateway reuses parsed source stamps while checking current file contents.

## Verification and reliability

Coding retains scoped compiler and test output, groups early diagnostics,
and distinguishes acceptance checks, baseline failures, and environment
problems. Exact repairs protect changed source. Checkout verification grants
bind to their task and observed inputs. The scheduler limits concurrent
workers, sequences conflicting effects, and holds acceptance checks until
required operations succeed.

Desktop and TUI show progress and approvals through their existing activity
surfaces. Desktop closes the local shell before releasing the workspace
writer. The Python 3.15 TUI regression fixtures now wait for rendered
activity and settled setup navigation.

## Measurements and limitations

A scripted comparison of nine fixtures across five repetitions per revision
produced 45 correct and verified completions on each revision. On the
candidate, structural navigation delivered 75 source lines across the
fixtures, compared with 5,200 through scripted text navigation. These
scenarios used a fixed fixture verifier. Live coding speed, provider token
consumption per resolved task, and SWE-bench resolution still require a
comparable evaluation. Optional language servers work within the admitted
source snapshot and may lack build metadata or libraries. [Integration report](coding-intelligence-part4.md)

## Installation and upgrade

After the release is published and its downloads are verified, upgrade an
installed Core with `python -m pip install --upgrade mana-agent==0.18.0`.
Install optional grammars with
`python -m pip install --upgrade 'mana-agent[repository-intelligence]==0.18.0'`.
Use the verified 0.18.0 standalone TUI archive or Desktop 0.2.0 package for
your operating system and architecture. Both bundle their own runtime.
Keep the existing Mana profile, credentials, and project state. If an
in-flight checkout check predates input binding, reselect and approve it
against the current source. [Installation guide](02-installation.md)
