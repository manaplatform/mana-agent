export type Project = { id: string; name: string; directory: string; git: boolean }
export type Session = { session_id: string; title: string; status: string; updated_at: string }
export type Message = {
  message_id: string; role: string; content: string; turn_id: string
  attachments?: Array<{ attachment_id: string; filename: string }>
}
export type Activity = {
  event_id: string; execution_id: string; sequence?: number; type: string
  turn_id?: string
  operation_id?: string; attempt_id?: string; operation_attempt_id?: string
  title?: string; message?: string; summary?: string; status?: string; category?: string
  started_at?: string; duration_ms?: number; metadata?: Record<string, unknown>
}
export type SessionActivity = Activity & { repository_id: string; conversation_id: string }
export type Mode = 'auto' | 'debug' | 'plan'
export type Permission = 'default' | 'auto_approve_safe' | 'full_access'
export type ModePrompt = {
  kind: 'mode.approval' | 'mode.clarification'; task_id: string; inbox_id: string; digest: string
  preview?: string; questions?: Array<{ field_id: string; prompt: string; choices: Record<string, string>; allow_free_form: boolean }>
}
export type Theme = 'system' | 'light' | 'dark'
export type Attachment = { id: string; name: string; size: number }
export type Task = {
  task_id: string; title: string; status: string; parent_task_id?: string; owner_agent_id?: string
  depends_on: string[]; blockers: string[]; verification_status?: string; aggregate_progress?: string; files_touched?: string[]
}
export type Execution = {
  id: string; agent: string; state: string; verification: string; waiting: string; blocker: string
  duration_ms: number | null; tokens: number; estimated_cost: number | null; actual_cost: number | null
  files: string[]; attempts: Array<{ id: string; number: number; state: string }>
}
export type Scope = { project: string }
export type SessionScope = Scope & { session: string }
export type ExecutionScope = SessionScope & { turn: string }
export type Approval = SessionScope & { request: string; kind: 'transactional' | 'server' | 'api'; approve: boolean }
export type Health = { ready: boolean; git: boolean; codex: boolean; desktopVersion: string; coreVersion: string }
export type Settings = {
  providers: { id: string; label: string; configured: boolean; base_url: string; default_base_url: string }[]
  provider: string; model: string; approval: string; coding_engine: string
}
export type CatalogModel = { id: string; capabilities: string[] }
export type ProviderModels = { provider: string; models: CatalogModel[] }
export type ModelCapabilitiesRequest = Pick<RuntimePreferences, 'provider' | 'model' | 'coding_model' | 'fast_model' | 'engine'> & { force?: boolean }
export type ModelCapabilities = { diagnostics: Partial<Record<'model' | 'coding_model' | 'fast_model', string>>; refresh_at: string | null }
export type ProjectView = 'evidence' | 'memory' | 'automations' | 'observability' | 'connectors' | 'fleet' | 'processes' | 'reports' | 'skills'
export type RuntimePreferences = {
  activity: 'minimal' | 'normal' | 'verbose'; provider: string; model: string; coding_model: string; fast_model: string
  adaptive_routing: boolean; lane_workers: number; engine: 'internal' | 'external'; tool_limit: number;
  adaptive_multi_agent: boolean; consultation: boolean; broadcast: boolean; coding_slots: number; tools_slots: number;
  approval: Permission; memory_timeout: number; log_retention: number
}
export type ComputerSettings = {
  enabled: boolean; allow_remote_control: boolean; require_local_confirmation_for_high_risk: boolean
  audit_enabled: boolean; audit_retention_days: number; allowed_paths: string[]
  permissions: Record<string, 'denied' | 'ask' | 'always'>
}
export type ComputerDecision = 'deny' | 'allow_once' | 'allow_session' | 'always_allow' | 'confirm'
export type ComputerRead = {
  settings: ComputerSettings; capabilities: Record<string, unknown> | null
  permissions: Array<{ permission_request_id: string; preview: string; permission_scope: string }>
  confirmations: Array<{ confirmation_request_id: string; preview: string }>
}
export type ProjectOperation = 'automation.delete' | 'automation.run' | 'process.stop' | 'process.restart' | 'skill.install' | 'report.generate'
export type InboxOperation = 'approve' | 'deny' | 'answer' | 'cancel'
export type InboxCard = {
  inbox_item_id: string; title: string; summary: string; status: string; risk_level: string; version: number
  allowed_responses: InboxOperation[]
  requested_fields: Array<{ field_id: string; prompt: string; choices: string[]; allow_free_form: boolean }>
}
export type ProjectViewRow = { id: string; title: string; summary: string; details: Record<string, unknown> }
export type CanvasComponent = {
  id: string; component: string; actions: { name: string; context: Record<string, unknown> }[]
  [property: string]: unknown
}
export type CanvasSurface = {
  surface_id: string; version: number; completed: boolean; components: CanvasComponent[];
  data_model: Record<string, unknown>
}
export type UpdateChannel = 'stable' | 'prerelease'
export type Update = { id: string; version: string; files: { name: string; sha256: string }[] }
export type McpTransport = 'stdio' | 'streamable_http' | 'sse'
export type McpImportSource = 'mana' | 'codex' | 'claude' | 'cursor'
export type ConnectionStatus = 'connected' | 'connecting' | 'disconnected' | 'disabled' |
  'authentication_required' | 'failed' | 'timeout' | 'rate_limited' | 'cancelled'
export type GitHubAccount = {
  username: string; name: string; avatar: string; scopes: string[] | null
  remaining?: number | null; reset_at?: number | null; retry_after?: number | null; verified_at: string
}
export type RegisteredTool = {
  id: string; name: string; description: string; provider: string; category: string
  effect: string; required_capabilities: string[]; modes: string[]; revision: string
  available: boolean; unavailability_reason: string; trust: string
}
export type IntegrationConnection = {
  status: ConnectionStatus; job?: string; message?: string; tools?: (Pick<RegisteredTool, 'name' | 'description'> & Partial<RegisteredTool>)[]; total?: number
  account?: GitHubAccount; verified_at?: string; remaining?: number | null; retry_after?: number | null; reset_at?: number | null
}
export type McpDefinition = {
  id: string; transport: McpTransport; command?: string; args?: string[]; url?: string; timeout_seconds?: number
  token_env?: string; env_refs?: Record<string, string>; header_refs?: Record<string, string>
  env?: Record<string, string>; headers?: Record<string, string>
}
export type McpServer = McpDefinition & {
  version: string; enabled: boolean; source?: string | null; has_credential: boolean
  hidden: { arguments: boolean; destination: boolean; references: boolean; legacy_environment: string[]; legacy_headers: string[] }
  connection?: IntegrationConnection
}
export type CredentialTarget = { kind: 'provider' | 'web' | 'external' | 'mcp'; id: string }
export type CredentialRow = CredentialTarget & {
  label: string; status: 'configured' | 'unconfigured' | 'unavailable'; source: string; testable: boolean; editable?: boolean
}
export type ApiCredentialState = 'active' | 'absent' | 'revoked' | 'unavailable'
export type GitHubSource = 'token' | 'gh_cli' | 'environment' | 'reference'
type Saved = { saved?: boolean; copied?: boolean; connection?: IntegrationConnection }
type Job = { job: string }
export type IntegrationMethods = {
  toolsCatalog: [undefined, RegisteredTool[]]
  mcpRead: [undefined, McpServer[]]
  mcpSave: [{ version: string; definition: McpDefinition }, Saved]
  mcpState: [{ server: string; version: string; action: 'enable' | 'disable' | 'remove' }, Saved]
  mcpProbe: [{ server: string; version: string }, Job]
  mcpImport: [{ source: McpImportSource }, { job: string; servers: McpServer[] } | null]
  mcpImportCommit: [Job, Saved]
  mcpExport: [undefined, Saved]
  credentialsRead: [undefined, { rows: CredentialRow[]; api: { state: ApiCredentialState; environment: boolean } }]
  credentialChange: [CredentialTarget & { value?: string | null }, Saved]
  credentialProbe: [CredentialTarget, Job]
  apiCredential: [{ action: 'generate' | 'rotate' | 'revoke' }, Saved]
  githubRead: [undefined, { source: GitHubSource | 'disabled'; reference: string; connection: IntegrationConnection }]
  githubProbe: [undefined, Job]
  githubConnect: [{ source: GitHubSource; reference: string; value: string }, Saved]
  githubDisconnect: [undefined, Saved]
  githubTokenHelp: [undefined, void]
  integrationJob: [Job, IntegrationConnection]
  integrationCancel: [Job, Saved]
}
export type DesktopAPI = {
  setTheme: (theme: Theme) => Promise<void>
  setSettingsVisible: (visible: boolean) => Promise<void>
  canvasSurfaces(scope: SessionScope): Promise<CanvasSurface[]>
  canvasAction(scope: SessionScope & { surface: string; component: string; name: string;
    action: string; context: Record<string, unknown> }): Promise<{ status: string }>
  canvasClose(scope: SessionScope & { surface: string; request: string }): Promise<{ closed: boolean }>
  nativeTerminal(project: string): Promise<{ opened: boolean }>
  version(): Promise<string>
  checkUpdate(channel: UpdateChannel): Promise<Update | null>
  downloadUpdate(id: string, name: string): Promise<string | null>
  health(): Promise<Health>
  projects(): Promise<Project[]>
  openProject(): Promise<Project | null>
  newProject(): Promise<Project | null>
  cloneProject(url: string): Promise<Project | null>
  recentProject(id: string): Promise<Project>
  connectTelegram(params: Scope & { token: string; transport: 'auto' | 'polling' | 'webhook';
    users: number[]; chats: number[]; webhook: string }): Promise<{ message?: string }>
  computer(scope: SessionScope): Promise<ComputerRead>
  configureComputer(settings: ComputerSettings): Promise<{ saved?: boolean }>
  approveComputer(params: SessionScope & { request: string; decision: ComputerDecision }): Promise<{ message?: string }>
  projectAction(params: Scope & { operation: ProjectOperation; target: string; digest?: string; text?: string }): Promise<{ message?: string }>
  inbox(scope: SessionScope): Promise<InboxCard[]>
  respondInbox(scope: SessionScope & { item: string; version: number;
    operation: InboxOperation; answers?: Record<string, string> }): Promise<InboxCard | { dismissed: boolean }>
  projectView(params: Scope & { view: ProjectView; query: string }): Promise<ProjectViewRow[]>
  sessions(project: string): Promise<Session[]>
  createSession(project: string): Promise<Session>
  deleteSession(scope: SessionScope): Promise<{ deleted: boolean }>
  session(scope: SessionScope): Promise<{ session: Session; messages: Message[] }>
  watchSession(scope: SessionScope): Promise<{ watching: boolean }>
  onActivity(listener: (activity: SessionActivity) => void): () => void
  events(scope: SessionScope, after: number): Promise<Activity[]>
  executions(scope: SessionScope): Promise<Execution[]>
  attach(scope: SessionScope): Promise<Attachment | null>
  start(scope: ExecutionScope & { text: string; mode: Mode; model: string; provider: string; permission: Permission; attachments: string[] }): Promise<{
    answer: string; error?: string; execution_id?: string; checkpoint_available?: boolean; next_prompt?: ModePrompt
  }>
  preview(scope: ExecutionScope): Promise<{ text: string }>
  steer(scope: ExecutionScope & { instruction: string; request_id: string }): Promise<unknown>
  cancel(scope: ExecutionScope): Promise<{ cancelled: boolean }>
  pause(scope: SessionScope & { task: string }): Promise<unknown>
  resume(scope: SessionScope & { task: string }): Promise<unknown>
  approve(params: Approval): Promise<unknown>
  respond(params: SessionScope & { task: string; request: string; digest: string;
    operation: 'approve' | 'deny' | 'answer'; answers: Record<string, string> }): Promise<{ dismissed?: boolean }>
  output(params: SessionScope & { turn: string; operation: string; attempt: string; operation_attempt: string;
    channel: 'stdout' | 'stderr' }): Promise<{ content: string; complete: boolean }>
  tasks(project: string): Promise<Task[]>
  gitStatus(project: string): Promise<{ status: string; history: string[]; branches: string[] }>
  gitAction(params: Scope & { operation: 'create_branch' | 'switch_branch' | 'commit'; value: string }): Promise<{ ok?: boolean; dismissed?: boolean }>
  gitDiff(params: Scope & { path: string; staged: boolean }): Promise<{ diff: string }>
  settings(): Promise<Settings>
  models(provider: string): Promise<ProviderModels>
  modelCapabilities(request: ModelCapabilitiesRequest): Promise<ModelCapabilities>
  preferences(): Promise<RuntimePreferences>
  configureRuntime(values: RuntimePreferences): Promise<{ saved?: boolean }>
  saveCredential(provider: string, key: string): Promise<{ saved?: boolean }>
  saveProviderUrl(values: { provider: string; base_url: string; previous_base_url: string }): Promise<{ saved: boolean }>
  integration<K extends keyof IntegrationMethods>(method: K, params: IntegrationMethods[K][0]): Promise<IntegrationMethods[K][1]>
  menuEvent(listener: (action: string) => void): () => void
}
