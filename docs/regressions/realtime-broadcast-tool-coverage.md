# Realtime Broadcast tool coverage

This inventory was derived from `builtin_tools().list()`, including the
registered alias spellings and their normalized Coding names. The executable
scope of a turn still comes from its host binding, the current assignment and
its ToolRunner admission. The inventory records source paths and fixture
coverage. The checked-in snapshot contains 106 Coding-surface built-ins.
The original gap count was 98. The new symbol-join fixture leaves 97
registrations identified only by the static inventory. Runtime counts and
observations require executing the full gate. The dynamic fixture binding
is outside the built-in count.

## Delivery paths

| Path | Authorized receipt and event | Model recipient and payload retrieval | Revision and replay |
| --- | --- | --- | --- |
| Native built-in | The dispatcher binds a registered policy. ToolRunner issues an operation receipt and commits `tool.settled` or `tool.waiting_approval` with it when the supervised Broadcast store is available. | The selecting Coding turn receives its correlated result. Tools can interpret a selected receipt from the same child and attempt through the Gateway's `analyze_tool_output` binding. | ToolRunner checks assignment and lease; scope-checked artifacts may remain available. Per-tool sibling freshness and replay need explicit coverage. |
| Versioned source | Native built-in, with a sanitized literal-file scope and versions recorded alongside the receipt. | An authorized sibling Coding decision may receive a bounded result through `NativeObservationInbox`. A supervised split assignment can wait for a selected literal result without taking a worker. Exact range edges first restore bounded source at the decision boundary. `context_read_artifact` still exposes manual pages by observation ID. | Replay and paging recheck producer, recipient, registration, workspace and selected file versions. Fragmented and truncated bodies have regression fixtures. Directory-wide and unversioned bodies need additional delivery coverage. |
| Registered projection | A read-only binding declares eligible output properties. ToolRunner settles the bounded, sanitized projection with the operation receipt. | Eligible siblings can receive listings and registered extension values. The idle-recipient Gateway fixture uses an extension value as an edit input. | Binding, grants, attempt and workspace are rechecked. A directory listing represents the observed directory result. |
| Command, Git and mutation receipt | ToolRunner projects bounded diagnostics, scoped change facts or a Git operation exit status. Where available, a verification reference carries a supervisor action and versions bound to the check. | Eligible siblings can inspect the observed outcome. Verification references carry an input digest and are advisory to the recipient's own completion. | The supervisor action, bound inputs and observed mutation revisions are rechecked where available. Raw Git and command output requires owner access. |
| Native batch | Parent receipt and individual child receipts. Shared workers publish each settled child before the aggregate. | Selecting Coding receives the provider-ordered aggregate. Eligible siblings can use versioned children and exact rows of the batch receipt. | Each child is authorized separately. A batch dependency validates required fields against a qualifying row or its envelope. |
| Gateway binding | The runtime installs an exact scoped implementation through `ModeWorkflow`; ToolRunner still applies. | Coding receives the correlated result; consultation also produces mission-scoped, attributed replies; Tools inference receives the selected receipt for interpretation. | Advisory revision, consultation current grant checks and lease ownership still apply. |
| Evidence binding | CodingEvidenceTools binds validation and coordinator behavior. Child evidence work uses the native tool route when admitted. | Selecting Coding sees the aggregate; qualifying child observations can reach a sibling before it. | Recheck child input revision and grants, and keep the original provider call/result correlation. |
| Host binding required | Catalog metadata is present. Execution requires a scoped implementation or applicable provider adapter. | A catalog entry alone supplies no model consumer. | No per-tool cross-agent proof is recorded. |
| Other surface | Registration lists the actual supported surfaces. The native Coding binder does not select those tools from this projection. | A separately authorized native binding would need its own consumer proof. | No native replay guarantee is recorded. |

## Effective sibling delivery on the dynamic runtime

The inventory below retains the baseline surface and fixture counts. The
dynamic runtime adds the host-bound `submit_coding_followup` registration.
It produces an owner receipt and a mission admission wake. It cannot grant
an effect from a raw message, peer proposal or untrusted result.

| Effective policy | Path | Delivery boundary |
| --- | --- | --- |
| Source and discovery | Registry identifies bounded reads, batch read aliases, search and structural navigation. ToolRunner retains version-bound result fragments. | Current authorized bodies and exact source rows. Explicit search subqueries retain their own scope and outcome. Missing artifact intervals can use a bounded authorized read. Unversioned and unsupported source views have status delivery where the recipient has the binding. |
| Listings | `ls` and `list_files` project registered fields and recheck bounded namespace versions. | Large or unversioned listings may have status delivery. |
| Evidence retrieval | ToolRunner stages the redacted final `retrieve_repository_evidence` projection with its canonical settlement after drift checks and ingestion. | Candidate anchors, coverage and retained result fragments. A candidate or excerpt establishes only its proven scope. Exact source delivery requires the excerpt itself or a qualifying restored read. |
| Mutation and command | ToolRunner projects scoped changes or bounded diagnostics and correlates the enclosing supervisor action. | Current applied paths and hashes or settled diagnostic facts. Raw output remains owner-scoped. |
| Verification | Checkout and isolated snapshot registrations expose bounded diagnostics and current input digests. | A failed check can satisfy a failed-result dependency. Completion verification still uses the supervisor-owned qualifying receipt. |
| Git | Supported diff and history selections use Git metadata and, for scoped worktree diffs, a local source version. | Bounded scoped diff or view facts. Unversioned Git bodies and broad outputs remain owner-scoped. |
| Dynamic and MCP bindings | Read-only registrations can declare bounded, schema-validated Broadcast fields. Repository bindings can also declare the literal file inputs used to prove read equivalence. | The consumer needs the exact current scoped binding. Undeclared, external and private artifact content has no shareable body. |
| Denied, cancelled and skipped | ToolRunner or the native dispatcher records the terminal result or the undispatched status. | Status selectors can use an exact operation identity. Status never supplies source or verification content. |

Source coverage joins use the working-tree revision and authorization scope.
Direct and child batch reads keep their own tool receipts. Supported literal
`cat` requests may reuse a complete current text result. Historical Git
content, arbitrary commands and mutations require their own execution paths.
At baseline `b69da8f3`, negative lexical reuse was limited to fully examined
literal files. The updated bounded-directory path requires an exhaustive
lexical result and a current namespace fingerprint. Batch search keeps the
scope and completion outcome of each subquery. Unbounded and incomplete
searches have no reusable namespace absence proof.

The live inbox and direct-read resume share bounded artifact restoration.
Compatible rows from the same receipt supply exact line unions, with source
intervals carried alongside the receipt ID. Restored slices retain verified
byte boundaries. ToolRunner can serve a current authorized snapshot or seek to
missing lines and report the actual interval and bytes read. The completion
matrix records the remaining runtime coverage gaps.

## Registry snapshot

| Tool | Registered aliases | Registry surfaces | Effect | Path | Proof source or gap |
| --- | --- | --- | --- | --- | --- |
| `api_docs_import` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `api_docs_import_semantic` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `api_docs_inspect` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_integration_delete` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `api_integration_get` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_integration_update` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `api_integrations_list` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_operations_search` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_request_execute` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `api_request_preview` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_workflow_decide` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `api_workflow_terminal` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `automation_create` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `automation_delete` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `automation_disable` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `automation_enable` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `automation_get` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `automation_list` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `automation_run_now` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `automation_status` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `automation_update` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `batch_cancel_job` | None | `coding`, `route` | external | Native built-in | No cross-agent fixture identified |
| `batch_check_status` | None | `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_create_job` | None | `coding`, `route` | external | Native built-in | No cross-agent fixture identified |
| `batch_download_results` | None | `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_get_status` | None | `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_list_jobs` | None | `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_retrieve_results` | None | `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_submit_requests` | None | `coding`, `route` | external | Native built-in | No cross-agent fixture identified |
| `browser` | None | `queue` | external | Other surface | No cross-agent fixture identified |
| `browser_back` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_check_links` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_click` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_close` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_download` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_inspect` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_open` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_screenshot` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_scroll` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_select` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_switch_tab` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_tabs` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `browser_type` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_upload` | None | `chat_catalog`, `route` | external | Other surface | No cross-agent fixture identified |
| `browser_wait` | None | `chat_catalog`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `canvas_create_surface` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `canvas_delete_surface` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `canvas_get_surface` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `canvas_list_surfaces` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `canvas_update_components` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `canvas_update_data` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `canvas_wait_for_action` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `analyze_tool_output` | None | `coding` | read_only | Gateway binding | Tools interpreter authority fixture |
| `consult_peer` | None | `coding` | read_only | Gateway binding | Owner first and late replies, replay and closure fixtures |
| `evidence_create` | None | None | mutation | Evidence binding | No cross-agent fixture identified |
| `evidence_delete` | None | None | mutation | Evidence binding | No cross-agent fixture identified |
| `evidence_list` | None | None | read_only | Evidence binding | No cross-agent fixture identified |
| `evidence_query` | None | None | read_only | Evidence binding | No cross-agent fixture identified |
| `evidence_read` | None | None | read_only | Evidence binding | No cross-agent fixture identified |
| `evidence_update` | None | None | mutation | Evidence binding | No cross-agent fixture identified |
| `integrate_repository_evidence` | None | None | read_only | Evidence binding | No cross-agent fixture identified |
| `investigate_repository` | None | None | read_only | Evidence binding | Gateway batch capacity and ordered aggregation fixture |
| `repository_evidence_get` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `repository_evidence_query` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `verify_coding_change` | None | None | command | Gateway binding | No cross-agent fixture identified |
| `browser_activate_tab` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `browser_close_tab` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `browser_get_active_page` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `browser_list_tabs` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `browser_open_url` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `browser_read_page` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `calendar_create_event` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `calendar_delete_event` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `calendar_list_events` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `calendar_update_event` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `clipboard_read` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `clipboard_write` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_active_app` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_capabilities` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_close_app` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_control_system` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_copy_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_create_directory` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_file_metadata` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_get_system_status` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_list_apps` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_move_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_open_app` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_open_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_permission_status` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_record_screen` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_rename_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_reveal_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_send_notification` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_set_system_volume` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_take_screenshot` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `computer_trash_path` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_get_status` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_next` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_pause` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_play` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_previous` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `media_set_volume` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `notes_create` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `notes_delete` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `notes_read` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `notes_search` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `notes_update` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `capability_load` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `capability_search` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `capability_unload` | None | None | read_only | Other surface | No cross-agent fixture identified |
| `conversation_context_read` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `memory_read` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `document` | None | `queue` | external | Other surface | No cross-agent fixture identified |
| `document_analyze` | None | `chat_catalog`, `coding` | read_only | Host binding required | No cross-agent fixture identified |
| `document_create` | None | `chat_catalog`, `coding` | mutation | Host binding required | No cross-agent fixture identified |
| `document_delete` | None | `chat_catalog`, `coding` | mutation | Host binding required | No cross-agent fixture identified |
| `document_detect` | None | `chat_catalog`, `coding` | read_only | Host binding required | No cross-agent fixture identified |
| `document_query` | None | `chat_catalog`, `coding` | read_only | Host binding required | No cross-agent fixture identified |
| `document_read` | None | `chat_catalog`, `coding` | read_only | Host binding required | No cross-agent fixture identified |
| `document_update` | None | `chat_catalog`, `coding` | mutation | Host binding required | No cross-agent fixture identified |
| `apply_patch` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `apply_patch_batch` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `create_file` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `delete_file` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `edit_file` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `multi_edit_file` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `write_file` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `email_account_status` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_accounts_list` | None | `chat_catalog`, `coding`, `route` | read_only | Host binding required | No cross-agent fixture identified |
| `email_archive` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_attachment_metadata` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_attachment_read` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_draft_create` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_draft_delete` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_draft_read` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_draft_send` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_draft_update` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_drafts_list` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_folders_list` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_forward` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_labels_list` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_labels_update` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_mark_read` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_mark_unread` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_read` | None | `chat_catalog`, `coding`, `route` | read_only | Host binding required | No cross-agent fixture identified |
| `email_reply` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_reply_all` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_restore` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_search` | None | `chat_catalog`, `coding`, `route` | read_only | Host binding required | No cross-agent fixture identified |
| `email_send` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_star` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_thread_read` | None | `chat_catalog`, `coding`, `route` | read_only | Host binding required | No cross-agent fixture identified |
| `email_trash` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `email_unstar` | None | `coding` | external | Host binding required | No cross-agent fixture identified |
| `git` | None | `queue` | command | Other surface | No cross-agent fixture identified |
| `git.add` | `git_add` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.branch` | `git_branch` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.checkout` | `git_checkout` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.clean` | `git_clean` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.commit` | `git_commit` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.config` | `git_config` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.create_branch` | `git_create_branch` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.diff` | `git_diff` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.fetch` | `git_fetch` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.generic` | `git_generic` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.help` | `git_help` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.log` | `git_log` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.merge` | `git_merge` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.pull` | `git_pull` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.push` | `git_push` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.rebase` | `git_rebase` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.remote` | `git_remote` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.reset` | `git_reset` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.restore` | `git_restore` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.revert` | `git_revert` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.show` | `git_show` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.stash` | `git_stash` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.status` | `git_status` | `chat_catalog`, `coding`, `route` | read_only | Native built-in | No cross-agent fixture identified |
| `git.switch` | `git_switch` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `git.tag` | `git_tag` | `chat_catalog`, `coding`, `route` | command | Native built-in | No cross-agent fixture identified |
| `approval_request` | None | `chat_catalog`, `coding` | external | Native built-in | No cross-agent fixture identified |
| `request_user_approval` | None | `chat_catalog`, `coding` | external | Native built-in | No cross-agent fixture identified |
| `wait_for_approval` | None | `chat_catalog`, `coding` | external | Native built-in | No cross-agent fixture identified |
| `mcp_resource_read` | None | `queue` | read_only | Other surface | No cross-agent fixture identified |
| `mcp_tool` | None | `queue` | external | Other surface | No cross-agent fixture identified |
| `cancel_media_generation` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `generate_image` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `generate_video` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `generate_voice` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `get_media_generation_status` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `remote_ssh_execute` | None | None | external | Other surface | No cross-agent fixture identified |
| `batch_apply_patches` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `batch_delete_files` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `batch_list_files` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `batch_move_files` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `batch_read_files` | None | `chat_catalog`, `coding` | read_only | Native batch | Parallel batch path fixture |
| `batch_write_files` | None | `chat_catalog`, `coding` | mutation | Native built-in | No cross-agent fixture identified |
| `call_graph` | None | `chat_catalog`, `coding` | read_only | Versioned source | No cross-agent fixture identified |
| `chunk_file` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `context_read_artifact` | None | `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `find_symbols` | None | `chat_catalog`, `coding` | read_only | Versioned source | No cross-agent fixture identified |
| `list_files` | None | `chat_catalog`, `coding` | read_only | Registered projection | No cross-agent fixture identified |
| `list_tools` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `ls` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `navigate_symbol` | None | `chat_catalog`, `coding` | read_only | Versioned source | No cross-agent fixture identified |
| `read_file` | None | `chat_catalog`, `coding` | read_only | Versioned source | Recovery, finalized-stream and retained-source fixtures |
| `read_skill` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `read_symbol` | None | `chat_catalog`, `coding` | read_only | Versioned source | Equivalent reads from two owners share a producer in the symbol-join fixture. Execution pending. |
| `repo_batch_read` | None | `chat_catalog`, `coding` | read_only | Native batch | Parallel batch path fixture |
| `repo_read` | None | `queue`, `route` | read_only | Other surface | No cross-agent fixture identified |
| `repository_map` | None | `chat_catalog`, `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `tool_contracts` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `code_edit` | None | `route` | mutation | Other surface | No cross-agent fixture identified |
| `command_inventory` | None | `route` | read_only | Other surface | No cross-agent fixture identified |
| `structure_analysis` | None | `route` | read_only | Other surface | No cross-agent fixture identified |
| `test_verification` | None | `route` | command | Other surface | No cross-agent fixture identified |
| `batch_search_files` | None | `chat_catalog`, `coding` | read_only | Native batch | Parallel batch path fixture |
| `github_search` | None | `chat_catalog`, `route`, `routing_model` | read_only | Other surface | No cross-agent fixture identified |
| `repo_batch_search` | None | `chat_catalog`, `coding` | read_only | Native batch | Parallel batch and Gateway fast-sibling fixtures |
| `repo_search` | None | `chat_catalog`, `coding` | read_only | Versioned source | Gateway fast-sibling barrier and scoped receipt fixture |
| `retrieve_repository_evidence` | None | `coding` | read_only | Native built-in | No cross-agent fixture identified |
| `web_search` | None | `chat_catalog`, `route`, `routing_model` | read_only | Other surface | No cross-agent fixture identified |
| `server_connect` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_container_list` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_container_run` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_database_backup` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_database_restore` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_deploy` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_directory_list` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_disk_inspect` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_file_download` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_file_patch` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_file_read` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_file_upload` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_file_write` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_firewall_apply` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_firewall_status` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_inspect` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_log_follow` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_log_read` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_network_inspect` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_package_install` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_package_remove` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_package_search` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_package_update` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_port_check` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_process_list` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_process_stop` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_reboot` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_service_enable` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_service_restart` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_service_start` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_service_status` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `server_service_stop` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shell_execute` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shell_session_resize` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shell_session_start` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shell_session_stop` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shell_session_write` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_shutdown` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_ssh_key_add` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_user_create` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `server_user_delete` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `taskboard_add_subtask` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_create_task` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_delete_task` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_get_progress` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `taskboard_list_tasks` | None | `chat_catalog` | read_only | Other surface | No cross-agent fixture identified |
| `taskboard_mark_completed` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_reopen_task` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_update_task` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `taskboard_verify_task` | None | `chat_catalog` | mutation | Other surface | No cross-agent fixture identified |
| `teach_explain` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `teach_list_flows` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `teach_replay` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `teach_start` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `teach_stop` | None | `chat_catalog` | external | Other surface | No cross-agent fixture identified |
| `run_command` | None | `chat_catalog`, `coding` | command | Native built-in | No cross-agent fixture identified |
| `run_lint` | None | `queue` | command | Other surface | No cross-agent fixture identified |
| `run_script_once` | None | `chat_catalog`, `coding` | command | Native built-in | No cross-agent fixture identified |
| `run_tests` | None | `queue` | command | Other surface | No cross-agent fixture identified |
| `shell` | None | `chat_catalog`, `coding` | command | Native built-in | No cross-agent fixture identified |
| `verify_project` | None | `chat_catalog`, `coding` | command | Native built-in | No cross-agent fixture identified |
| `verify_selected_commands` | None | None | command | Other surface | No cross-agent fixture identified |

## Runtime bindings and outcome paths

| Case | Selection and settlement | Actual consumer and evidence |
| --- | --- | --- |
| Registered dynamic Coding tool | `ToolExecutionDispatcher.bind_runtime` combines its scoped registration and implementation, validates identity and revision, then uses ToolRunner. | The Gateway fast-result fixture checks the distinct sibling uses the declared extension field before a held search or model finishes. Denial and replay evidence remain open. |
| Session or protocol extension | `register_host_binding` and `ToolCallGate` bind the registered implementation. | Own transport result on its granted surface. A cross-agent subscription and a scoped consumer fixture remain required. |
| Provider-hosted programmatic call | The original caller ID reaches the normal ToolRunner route with mode `programmatic`. | Tool responses remain correlated with the hosted program. The SDK's own execution output is outside the ToolRunner route. |
| Retrieval-specific settlement | `retrieve_repository_evidence` retains the final body after repository evidence ingestion and commits the operation receipt and event. | Calling Coding turn receives the result. Full sibling consumption and replay of a retrieval receipt need a fixture. |
| Shared or exact-source cache hit | ToolRunner admits the receiving call with its own ID and produces a reused receipt when the read body is current. | Calling Coding receives the cached body. Eligible sibling consumption requires the same checked versions and grants. |
| Scheduler skip or pre-admission rejection | Host policy or dependency prevents execution. The scheduler emits `tool.not_dispatched` for skipped or rejected graph nodes without a ToolRunner receipt. | Calling Coding sees the reason. Eligible siblings can receive the scoped status. Remaining rejection paths and downstream proof require coverage. |
| Failed, no-match, cancelled or awaiting approval | The ToolRunner receipt carries the actual status, and an approval pause uses `tool.waiting_approval`. No-match is a successful observation with no matches. | Owner receives the status. No-match literal search can reach an eligible sibling. Explicit downstream proof for the other outcomes remains required. |
| Partial batch | Child receipts retain individual success, failure and output limits while the parent aggregate preserves input order. | Owner receives the aggregate. A valid sibling can receive eligible children independently. |
| Native sibling source wait | An eligible split assignment selects `wait_for_sibling_source` at a direct provider boundary. It waits on the committed inbox. The operation has no ToolRunner execution receipt because it runs no tool. | A matched observation settles the original wait call. `test_gateway_uses_fast_sibling_result_before_slow_search_and_model_settle` verifies the dependent edit when run. |
| Idle recipient and shared-read recovery | A commit signal wakes an eligible recipient. The existing execution journal wakes a follower when the producer's future is outside its pool. | Gateway barriers assert recipient inputs. The ToolRunner fixture covers separate pools and promotion after retirement. Actual process-loss evidence is pending. |
| Paged sibling result | The host retrieves complete retained bodies through the current scoped observation ID. No producer artifact reference is granted to the recipient. | `test_durable_native_job_and_scoped_sibling_observation` covers in-scope paging, source drift, denied tools and foreign missions. Gateway model use of a paged result is pending. |
| Revoked or foreign recipient | No scoped result is consumed after a grant, registration, lease, workspace or source revision check fails. | The literal-source fixture covers denied, changed and foreign scopes. Broader outcomes require individual tests. |

The source fixtures named here are user-run. The complete acceptance gate
requires evidence from actual decision inputs, including outcomes and
authorized recipients whose rows still show a gap.
