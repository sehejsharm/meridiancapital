/** Mirrors the snapshot contract published by the engine (engine/runner.py). */

import type { AngelLogin } from "./angelLogin.ts";
import type { LossExits } from "./lossExits.ts";
import type { SlippageReport } from "./slippage.ts";

export type EnginePhase =
  | "MARKET CLOSED"
  | "IN POSITION"
  | "HALTED"
  | "SCANNING"
  | "PRE-ENTRY WINDOW"
  | "ENTRY WINDOW CLOSED";

export type TradingMode = "paper" | "live";

export type EventLevel = "debug" | "info" | "ok" | "warn" | "error" | "critical";

export interface Snapshot {
  ts: string;
  engine: {
    version: string;
    mode: TradingMode;
    phase: EnginePhase;
    pid: number;
    uptime_sec: number;
    banner: string;
    build: string;
  };
  market: {
    open: boolean;
    session_date: string;
    entry_window: {
      start: string;
      cutoff: string;
      force_close: string;
      open_now: boolean;
    };
  };
  account: {
    equity: number;
    start_equity: number;
    peak_equity: number;
    week_start_equity: number;
    day_pl: number;
    day_pl_pct: number;
    realised_today: number;
    realised_week: number;
    drawdown_pct: number;
    currency: string;
    /** Angel's own money figures (v8 programs and later). */
    money?: AngelMoney | null;
  };
  signal: {
    spot: number | null;
    channel_high: number | null;
    channel_low: number | null;
    lookback: number;
    view: string;
    state: "break_up" | "break_down" | "inside" | "unknown";
    room_up: number | null;
    room_down: number | null;
    bar_close: number | null;
    bar_age_sec: number | null;
    bars_loaded: number;
    divergence_pts: number | null;
    divergence_limit: number;
    next_strike: number | null;
  };
  position: Position | null;
  guards: Guards;
  health: {
    clock_drift_sec: number | null;
    broker_connected: boolean;
    broker_client_id: string | null;
    api: ApiStats | null;
    contracts_loaded: number;
    telemetry_dropped: number;
    last_error: string | null;
  };
}

/** IV and Greeks of the held contract at its live premium (a program's position). */
export interface PositionGreeks {
  iv: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  theta_position: number | null;
  delta_position: number | null;
  dte: number;
}

/** Lots a program buys later in the same trade, if it goes its way (Ganesh Kavach v25: 1 lot, then 3 more at +18%). */
export interface AddedLots {
  state: "waiting" | "due" | "sent" | "bought" | "none";
  planned: number;
  /** How many were added; 0 until they are bought. */
  lots: number;
  /** The price at which they are bought, and the price they were bought at. */
  at_price: number | null;
  price: number | null;
  /** Once bought: the price the stop of all the lots never goes under. */
  stop: number | null;
  /** "14:00": not bought after this time. */
  until: string | null;
  /** Why not, or what it is waiting for, in the program's own words. */
  why: string | null;
}

export interface Position {
  greeks?: PositionGreeks | null;
  tsym: string;
  side: "CE" | "PE";
  strike: number;
  expiry: string;
  view: string;
  lots: number;
  qty: number;
  entry_premium: number;
  live_premium: number | null;
  gain_pct: number | null;
  peak_pct: number;
  /** Only when lots were added at another price: the first price, which the exit rules count from (entry_premium is
   *  then the average paid), and the best gain on it. Null otherwise; absent from an older server. */
  rule_entry?: number | null;
  rule_peak_pct?: number | null;
  added?: AddedLots | null;
  unrealised: number | null;
  notional: number;
  stop_price: number;
  stop_pct: number;
  stop_state: string;
  /** Whether a stop order is resting at Angel. Null: the program does not say, or it is on paper. Absent
   *  from control planes older than this field. */
  exchange_stop?: boolean | null;
  /** Null when the strategy has no fixed target and the stop trails instead. */
  target_pts: number | null;
  /** How far behind the best price the stop trails, in % of the entry premium. */
  trail_pct?: number | null;
  index_move_pts: number | null;
  spot_entry: number;
  opened_ts: string;
  hold_min: number;
  /** What the exit will do next, from the running program's own settings (display only). */
  exit_plan?: ExitPlan | null;
}

export interface Guards {
  halted: boolean;
  week_halted: boolean;
  locked_profit: boolean;
  trades_today: number;
  max_trades_day: number;
  consec_losses: number;
  consec_loss_halt: number;
  daily_loss_used: number;
  daily_loss_limit: number;
  weekly_loss_used: number;
  weekly_loss_limit: number;
  profit_lock_progress: number;
  profit_lock_target: number;
  drawdown_stop: number;
  min_capital: number;
  capital_ok: boolean;
  deploy_fraction: number;
  per_trade_equity_cap: number;
  per_trade_risk_rs: number;
  max_lots: number;
}

export interface SystemStatus {
  engine: {
    running: boolean;
    pid: number | null;
    mode: TradingMode;
    adopted?: boolean;
    uptime_sec?: number | null;
    last_exit_code?: number | null;
    last_stop_reason?: string;
    restarts_this_session?: number;
    manual_override?: boolean;
    last_start_error?: string;
    /** The engine's own last lines, kept only when it exited badly. */
    last_output?: string[];
  };
  schedule: {
    enabled: boolean;
    now_ist: string;
    is_trading_day: boolean;
    in_session_window: boolean;
    next: { action: "start" | "stop" | "none"; at: string | null; day: string | null };
    holiday_count: number;
    calendar_configured: boolean;
    /** The year whose NSE list should be here by now and is not, else null. Absent from an older server. */
    calendar_missing_year?: number | null;
    /** Closures to announce on the deck. Absent from an older server. */
    closures?: Closures;
    last_tick: string | null;
    last_decision: string;
    manual_override: boolean;
    /** How often a day a program that ended with an error is started again by itself. 0: never (an older server
     * answers 5 and does not do it). */
    max_restarts_per_session: number;
    /** Today's special session (Muhurat trading), when there is one. */
    special_today?: (SpecialSession & { runs_from: string; stops_at: string }) | null;
    in_special_window?: boolean;
    special_upcoming?: SpecialSession[];
  };
  offline_note: { ts: string; reason: string; mode: string } | null;
  operator: string;
  fund: string;
  fleet: FleetOverview;
  /** The built-in engine is removed from the desk: its panels are not shown. */
  builtin_retired?: boolean;
  /** A staging copy of the desk: paper only. */
  staging?: boolean;
  /** Crash loops the operator has not acknowledged (app/reliability.py). */
  alerts?: CrashAlert[];
}

export interface CrashEpisode {
  algo_id: string;
  name?: string;
  key: string;
  first_exit: string;
  last_exit: string;
  exits: number;
  codes: (number | null)[];
  mode: string | null;
}

export interface CrashAlert extends CrashEpisode {
  kind: "crash_loop";
}

export interface ApiErrorDay {
  date: string;
  timeouts: number;
  rate_limits: number;
  upstream: number;
  /** Angel's API not answering at all (connection reset, pool exhausted); older servers do not send it. */
  connection?: number;
  other_errors: number;
  total: number;
}

export interface ReliabilityReport {
  /** What the real-money figures were matched against, and when (absent on an older server). */
  reconciliation?: import("./reconciliation").ReconciliationSummary | null;
  days: number;
  since: string;
  algo_id: string | null;
  algo_name: string | null;
  api: {
    daily: ApiErrorDay[];
    weekly: (Omit<ApiErrorDay, "date"> & { week_of: string })[];
    totals: Omit<ApiErrorDay, "date">;
    trend: { this_week: number; last_week: number; change_pct: number | null } | null;
  };
  divergence: {
    events: { ts: string; pts: number; algo_id: string; after_close?: boolean }[];
    count: number;
    max_pts: number | null;
    in_session_count?: number;
    in_session_max_pts?: number | null;
  };
  runs: { loops: CrashEpisode[]; crashes: CrashEpisode[]; abnormal_exits: number; total_runs: number };
  uptime: { daily: { date: string; pct: number; down_min: number; off_min?: number }[]; overall_pct: number | null };
  alerts: CrashAlert[];
  thresholds: { loop_gap_min: number; loop_threshold: number };
  /** Critical alerts waiting for an acknowledgement (backend app/escalation.py; absent on an older server). */
  escalation?: EscalationState;
}

/** One critical alert kept open until acknowledged: reminded, then escalated (backend app/escalation.py). */
export interface EscalatedAlert {
  id: string;
  kind: string;
  level: string;
  title: string;
  text: string;
  state: "open" | "acknowledged" | "resolved" | "expired";
  first_ts: string;
  last_ts: string;
  renotified: number;
  escalated: boolean;
  escalated_ts: string | null;
  acked_ts: string | null;
  acked_by: string | null;
  closed_ts: string | null;
  next_reminder_ts?: string | null;
}

export interface EscalationState {
  policy: {
    renotify_min: number;
    escalate_after: number;
    max_renotify: number;
    expire_hours: number;
    second_channel: { telegram: boolean; webhook: boolean };
  };
  open: EscalatedAlert[];
  recent: EscalatedAlert[];
}

/** The API's own SLO figures (backend app/telemetry.py, GET /api/reliability/slo). */
export interface SloGroup {
  group: string;
  requests: number;
  errors: number;
  availability_pct: number;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms?: number | null;
}

export interface SloReport {
  window_sec: number;
  since: string;
  availability_pct: number | null;
  requests: number;
  errors: number;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms?: number | null;
  groups: SloGroup[];
  feed: { samples: number; fresh_pct: number | null; last_fresh: boolean | null };
  /** Reads in the last hour that found every slot taken: how many waited, the longest wait, how many were turned away. */
  read_queue?: { waited: number; turned_away: number; longest_ms: number | null };
  targets: { availability_pct: number; p95_ms: number; feed_fresh_pct: number };
}

export interface TradeRow {
  /** Delta and IV at entry, delta at exit (Black-Scholes from the trade's own prices); null when unknown. */
  greeks?: { delta_in: number | null; iv_in: number | null; delta_out: number | null };
  id: number;
  entry_ts: string;
  exit_ts: string | null;
  session_date: string;
  mode: TradingMode;
  view: string | null;
  side: "CE" | "PE" | null;
  strike: number | null;
  expiry: string | null;
  tsym: string | null;
  lots: number | null;
  qty: number | null;
  entry_prem: number | null;
  exit_prem: number | null;
  spot_entry: number | null;
  spot_exit: number | null;
  peak_pct: number | null;
  gross: number | null;
  charges: number | null;
  net: number | null;
  reason: string | null;
  hold_min: number | null;
  equity: number | null;
  pnl_source: "angel" | "estimate" | null;
  /** Angel's own charges and net (its ledger, or its balance right after the trade). */
  charges_angel?: number | null;
  net_angel?: number | null;
  reconciled?: "Angel ledger" | "Angel balance" | "recorded";
  /** Matched per day against the Angel ledger: the session whose opening balance closed it. */
  reconciled_on?: string | null;
  /** Money that moved outside trading around this session (a deposit or withdrawal). */
  ledger_gap?: number | null;
  /** The one category the row's mark and the header's counts read. */
  match?: "matched" | "fund_transfer" | "provisional";
}

/** The Angel app's Trading Balance Summary, line for line. */
export interface AngelMoney {
  balance: number | null;
  opening_balance: number | null;
  /** In Angel's trading balance but not its available cash (funds paid in, not yet settled). */
  added?: number | null;
  day_gross: number | null;
  realised_gross: number | null;
  charges: number | null;
  /** True while a trade is open: the charges include an estimate for its buy. */
  charges_estimated: boolean;
  equity: number | null;
  day_net: number | null;
  source: string | null;
  rms: Record<string, number>;
}

export interface TradeStats {
  n: number;
  wins: number;
  losses: number;
  win_rate: number;
  net: number;
  gross: number;
  charges: number;
  best: number;
  worst: number;
  avg_hold: number;
  /** Trades whose net was exactly 0.00: neither won nor lost. */
  breakeven?: number;
  profit_factor?: number | null;
  expectancy?: number | null;
  /** Closed real-money trades matched to Angel, on sessions nothing else moved the balance. */
  reconciled?: number;
  /** Trades on sessions a deposit or withdrawal moved the balance (shown "moved outside trading"). */
  fund_transfer?: number;
  /** Trades still on the program's own figure. */
  provisional?: number;
  scope?: string;
}

export interface EventRow {
  id: number;
  ts: string;
  level: EventLevel;
  source: string;
  message: string;
  extra: Record<string, unknown> | null;
  algo_id?: string;
  /** The line's structured type (backend shared/event_types.py), e.g. "order.rejected"; severity is its level. */
  type?: string | null;
  /** The key repeats are collapsed by; null for a line that never collapses (trades, orders, settings). */
  fp?: string | null;
  /** A collapsed group (`group=1`): how many lines, and the first and last of them. */
  count?: number;
  first_ts?: string;
  last_ts?: string;
  first_id?: number;
}

export interface EventPage {
  events: EventRow[];
  /** Pass as `before_id` for the next (older) page; null on the last. */
  next_cursor: number | null;
  raw?: boolean;
  grouped?: boolean;
}

export interface EquityPoint {
  ts: string;
  equity: number;
  realised_today: number | null;
  peak_equity: number | null;
  day_pl: number | null;
}

export interface DailyEquityPoint {
  session_date: string;
  equity: number;
  day_pl?: number | null;
  /** "Angel ledger", "Angel balance" or "recorded". */
  source?: string;
}

export interface Holiday {
  day: string;
  label: string;
  /** "NSE" for the published list loaded automatically, "operator" for one added by hand. */
  source?: string;
}

export interface Closure {
  day: string;
  label: string;
}

export interface Closures {
  /** Set on a holiday. */
  today: Closure | null;
  /** Every holiday between today and the next session. */
  ahead: Closure[];
  next_session: string | null;
  next_holiday: Closure | null;
}

export interface CommandRow {
  id: number;
  created_ts: string;
  action: string;
  issued_by: string | null;
  status: string;
  result: string | null;
  algo_id?: string;
}

export type TuningKind = "int" | "float" | "pct" | "money" | "time";

export interface TuningParam {
  key: string;
  group: string;
  label: string;
  kind: TuningKind;
  default: number | string;
  min: number;
  max: number;
  step: number;
  help: string;
  riskier_up: boolean;
}

export interface TuningPayload {
  params: TuningParam[];
  groups: string[];
  defaults: Record<string, number | string>;
  overrides: Record<string, number | string>;
  effective: Record<string, number | string>;
  changed: string[];
  riskier: string[];
  engine_running: boolean;
  pending_restart: boolean;
  confirm_phrase: string;
  /** Whose parameters these are: only the built-in engine reads this form. */
  applies_to?: { engine: "builtin"; name: string; version: string };
}

/** One parameter of an uploaded program: what it logged at startup, what its code says. */
export interface ProgramConfigRow {
  key: string;
  label: string;
  kind: TuningKind;
  running: number | string | null;
  running_known: boolean;
  code: number | string | null;
  code_known: boolean;
  builtin: number | string | null;
  builtin_known: boolean;
  /** The running process and its active code disagree. */
  drift: boolean;
  differs_from_builtin: boolean;
}

export interface ProgramConfigReport {
  algo_id: string;
  name: string;
  mode: "paper" | "live" | null;
  running: { logged_ts: string | null; event_id: number } | null;
  /** Is the process running now? false: "running" is what it ran at its last start, and nothing is drift. */
  running_now?: boolean | null;
  code: { version: number | null; sha256: string; program_version?: string | null; program_label?: string | null } | null;
  rows: ProgramConfigRow[];
  drift: string[];
  differs_from_builtin: string[];
  /** Settings new or changed in the active upload (against the one before) that have no row in the table. */
  unlisted?: { key: string; value: number | boolean | null; was: number | boolean | null; change: "new" | "changed" }[];
}

// ── fleet ────────────────────────────────────────────────────────────────────
export interface FleetAlgo {
  algo_id: string;
  name: string;
  kind: "builtin" | "uploaded";
  running: boolean;
  pid: number | null;
  mode: "paper" | "live";
  /** Whether it reads the desk's control file (programs from v13). Absent from an API that does not say. */
  control_file?: boolean;
  /** Told by the desk to take no new entries (it reads the control file). */
  entries_halted?: boolean;
}

export interface FleetOverview {
  algos: FleetAlgo[];
  running: number;
  live_running: number;
  total: number;
}

// ── algo registry ────────────────────────────────────────────────────────────
export interface GateCheck {
  key: string;
  title: string;
  spec: string;
  passed: boolean;
  detail: string;
  critical: boolean;
}

export interface GateReport {
  passed: boolean;
  error: string | null;
  total: number;
  failed: number;
  checks: GateCheck[];
  scan?: { ok: boolean; errors: string[]; imports: string[] };
  name?: string;
  /** Set for a standalone program: it runs as written, so nothing was gated. */
  program?: boolean;
  note?: string;
}

export interface AlgoVersion {
  id: number;
  algo_id: string;
  version: number;
  created_ts: string;
  uploaded_by: string | null;
  sha256: string;
  status: "pending" | "passed" | "failed" | "program";
  gate_report: string | null;
  /** What the file itself says ("v24", "Config #5 v17-3L"); `version` only counts uploads. Absent on an older server. */
  program_version?: string | null;
  program_label?: string | null;
}

/** The gate's opinion of the active version. Advice, not a permission. */
export interface GateSummary {
  status: string;
  gate_passed: boolean;
  runnable: boolean;
}

export interface Algo {
  /** Full paper sessions the active version has run; the desk warns before real money when short. */
  paper_first?: PaperFirst | null;
  id: string;
  name: string;
  /** The name people see ("Ganesh Kavach"); the file-style name when the server has none. */
  display_name?: string | null;
  /** Which Angel One account it trades, as the owner labelled it. Masked while presenting. */
  angel_account_label?: string | null;
  /** Which Angel login the server gives it. For the owner only; absent on an older server. */
  angel_login?: AngelLogin;
  kind: "builtin" | "uploaded";
  mode: "paper" | "live";
  active_version: number | null;
  enabled: boolean;
  created_ts: string;
  notes: string | null;
  versions: AlgoVersion[];
  active: AlgoVersion | null;
  gate: GateSummary;
  /** How it runs: the built-in, a strategy module the engine calls, or a
   *  standalone program started as its own process. */
  runtime_kind?: "builtin" | "strategy" | "program" | "invalid" | "none";
  runtime: {
    running: boolean;
    pid: number | null;
    mode: string;
    uptime_sec?: number | null;
    last_exit_code?: number | null;
    last_stop_reason?: string;
    /** A stop already sent and not finished: when (epoch seconds) and by whom. Absent on an older server. */
    stopping?: { since: number; reason: string } | null;
  };
  /** The algorithm's last recorded figures, kept after it stops. */
  last?: AlgoLast | null;
  /** Today's last few lines from it and its supervisor, oldest first; only
   *  this run's while it runs. */
  recent?: AlgoLine[];
  /** Set when this registration is the paper twin of another algorithm. */
  shadow_of: string | null;
}

export interface AlgoLine {
  ts: string;
  level: string;
  source: string;
  message: string;
}

export interface AlgoLast {
  ts: string;
  pid: number | null;
  mode: TradingMode | null;
  phase: EnginePhase | null;
  account: {
    equity: number | null;
    day_pl: number | null;
    day_pl_pct: number | null;
    peak_equity: number | null;
    realised_today: number | null;
    realised_week: number | null;
    /** Angel's own figures (v8 programs), so the card names its numbers as the deck does. */
    money?: AngelMoney | null;
  } | null;
  position: {
    tsym: string | null;
    side: "CE" | "PE" | null;
    strike: number | null;
    lots: number | null;
    qty: number | null;
    entry_premium: number | null;
    live_premium: number | null;
    gain_pct: number | null;
    unrealised: number | null;
    greeks?: PositionGreeks | null;
    stop_price?: number | null;
  } | null;
}

export interface AlgoList {
  algos: Algo[];
}

// ── deck feeds ───────────────────────────────────────────────────────────────
export interface HealthCheck {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  state: "ok" | "warning" | "critical" | "unknown";
  detail: string;
}

export interface HealthDetail {
  state: "ok" | "warning" | "critical" | "unknown";
  uptime_seconds: number;
  load_average: number[] | null;
  checks: HealthCheck[];
  /** The commit the server runs; absent from a server older than this field. */
  build?: { commit: string | null; committed: string | null; fingerprint?: string | null };
}

export interface NewsItem {
  source: string;
  title: string;
  link: string;
  summary: string;
  published: string | null;
}

export interface NewsPayload {
  items: NewsItem[];
  fetched_at: string | null;
  age_seconds: number;
  stale: boolean;
  sources: string[];
  errors: string[];
}

export interface TickerPayload {
  spot: number | null;
  bar_close: number | null;
  channel_high: number | null;
  channel_low: number | null;
  ts: string | null;
  source_algo: string | null;
  server_time: string;
  live: boolean;
  /** "engine", or the chart's public feed when no engine is running. */
  source?: string | null;
  /** True when the price is the public feed's, a minute or so behind. */
  delayed?: boolean;
  label?: string | null;
}

// ── reports ──────────────────────────────────────────────────────────────────
export interface ReportSummary {
  /** How the period fits with every real-money trade (null for a paper-only period). */
  context?: import("./reportContext").ReportContext | null;
  /** Whose money the figures are: real money whenever the period has any. */
  scope?: "real money" | "paper";
  /** Trades listed in the report but outside those figures (paper beside real). */
  not_counted?: number;
  trades: number;
  open_trades: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  net_pnl: number;
  gross_profit: number;
  gross_loss: number;
  profit_factor: number | null;
  largest_win: number;
  largest_loss: number;
  average_trade: number;
  total_charges: number;
  /** The worst fall of cumulative trading P&L from its high, in rupees (trading only:
   *  never money taken out of the account). */
  max_drawdown_rs?: number;
  /** That fall as a share of the equity at its high (opening capital + cumulative net); null without
   *  an opening balance. */
  max_drawdown_pct: number | null;
  /** The return basis: Angel's opening balance of the period's first session, and that session. */
  opening_capital?: number | null;
  opening_capital_date?: string | null;
  return_pct?: number | null;
  return_basis?: string;
  breakeven?: number;
  /** The selected period and every trade since inception, the same figures side by side. */
  period?: MetricsBlock;
  since_inception?: MetricsBlock;
  metric_rows?: { label: string; key: keyof MetricsBlock; kind: "money" | "pct" | "ratio" | "int" }[];
  /** What the real-money trades were matched against, and when (null for a paper-only period). */
  reconciliation?: import("./reconciliation").ReconciliationSummary | null;
  /** Errors and criticals the journal logged in the period — a reliability figure, not trading. */
  errors: number;
  matched_to_angel?: number;
  fund_transfer_trades?: number;
  provisional_trades?: number;
}

/** One column of the Reports page's side-by-side figures (backend app/metrics_core.py). */
export interface MetricsBlock {
  start: string | null;
  end: string | null;
  trades: number;
  wins: number;
  losses: number;
  breakeven: number;
  net: number;
  win_rate_pct: number | null;
  profit_factor: number | null;
  expectancy: number | null;
  avg_win: number | null;
  avg_loss: number | null;
  payoff: number | null;
  return_pct: number | null;
  opening_capital: number | null;
  opening_capital_date: string | null;
  return_basis: string;
  max_drawdown_rs: number | null;
  max_drawdown_pct: number | null;
  max_drawdown_duration_days: number;
  sharpe_per_trade: number | null;
  sortino_per_trade: number | null;
  sharpe_annual: number | null;
  sortino_annual: number | null;
  sessions: number;
  few_sessions: boolean;
}

export interface ReportPayload {
  /** The first session on record (the default start). */
  inception?: string | null;
  title: string;
  algo_id: string;
  start: string;
  end: string;
  generated_at: string;
  summary: ReportSummary;
  trades: TradeRow[];
  equity: EquityPoint[];
  /** Cumulative trading P&L after each closed trade; ends at the period's net. */
  pnl_curve?: EquityPoint[];
  events: EventRow[];
  /** How many log lines the period has. The page links to the Journal, so `events` comes empty. */
  events_total?: number;
  /** Every real fill against the price the program acted on (backend/app/slippage.py); absent on an older server. */
  slippage?: SlippageReport | null;
}

// ── engine room ──────────────────────────────────────────────────────────────
export interface RateEndpoint {
  endpoint: string;
  cap_per_sec: number;
  rate_per_sec: number;
  utilisation: number;
  calls: number;
  throttled: number;
  cooling_off: boolean;
  account_calls_this_second: number | null;
}

/** Where a v6+ program's one-minute closes come from. */
export interface PriceFeed {
  source: "stream" | "candles";
  stream_connected: boolean;
  stream_verified: boolean;
  stream_off_reason: string | null;
  stream_error: string | null;
  tick_age_sec: number | null;
  reconnects: number;
  stream_minutes: number;
  candle_reads: number;
  fallbacks: number;
  checks: number;
  check_refused: number;
  check_max_diff: number | null;
  refused: number;
  last_refusal: string | null;
}

export interface ApiStats {
  calls: Record<string, number>;
  total_calls: number;
  waited_sec: number;
  throttles: number;
  window_sec: number;
  shared_budget: boolean;
  shared_waited_sec: number;
  endpoints: RateEndpoint[];
  peak_utilisation: number;
  /** Absent for programs older than v6. */
  feed?: PriceFeed | null;
}

export interface ShadowSide {
  trades: number;
  gross: number;
  charges: number;
  net: number;
  wins: number;
}

export interface ShadowSession {
  session_date: string;
  live: ShadowSide;
  paper: ShadowSide;
  drag: number;
  drag_pct_of_paper: number | null;
  both_traded: boolean;
}

export interface ShadowComparison {
  configured: boolean;
  live_algo_id: string;
  shadow_algo_id: string | null;
  sessions?: ShadowSession[];
  paired_sessions?: number;
  totals?: {
    live_net: number;
    paper_net: number;
    drag: number;
    drag_pct_of_paper: number | null;
    charges_paid: number;
    slippage_est: number;
    avg_drag_per_session: number | null;
  };
}

// ── market view ──────────────────────────────────────────────────────────────
export interface NiftyBar {
  /** IST wall-clock, as seconds since the epoch read as UTC. */
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
}

export interface NiftyChartPayload {
  source: "angel" | "yahoo" | null;
  label: string | null;
  bars: NiftyBar[];
  age_seconds?: number | null;
  stale?: boolean;
  error?: string;
}

/** One side of a strike, as the trading program wrote it: a program may leave the optional figures out. */
export interface ChainSide {
  tsym: string;
  token: string;
  ltp: number | null;
  change?: number | null;
  change_pct?: number | null;
  volume: number | null;
  oi: number | null;
  bid: number | null;
  ask: number | null;
  high?: number | null;
  low?: number | null;
  /** Implied volatility, in percent. */
  iv: number | null;
  delta: number | null;
  gamma?: number | null;
  /** Rupees per unit per calendar day. */
  theta?: number | null;
  /** Rupees per unit per one point of volatility. */
  vega?: number | null;
}

export interface ChainRow {
  strike: number;
  ce: ChainSide | null;
  pe: ChainSide | null;
}

export interface ChainPayload {
  available: boolean;
  reason?: string;
  ts?: string;
  spot?: number;
  expiry?: string;
  dte?: number;
  atm?: number;
  lot?: number;
  highlight?: {
    tsym: string;
    token: string;
    source: "engine" | "account";
    qty?: number | null;
    strike?: number | null;
    right?: "CE" | "PE" | null;
    expiry?: string | null;
  } | null;
  rows?: ChainRow[];
  model?: string;
  age_seconds?: number | null;
  stale?: boolean;
  /** A running standalone program's own contract, when the chain is not fetched. */
  program?: ProgramContract | null;
  /** Worked out on the server from the strikes shown (backend/app/market.py). */
  analytics?: ChainAnalytics;
}

export interface ChainAnalytics {
  pcr_oi: number | null;
  pcr_volume: number | null;
  max_pain: number | null;
  max_call_oi: number | null;
  max_put_oi: number | null;
  max_oi: number;
  atm_iv: number | null;
  skew: { put_strike: number; call_strike: number; put_iv: number; call_iv: number; skew: number } | null;
  /** Change in OI since the day's first reading, by contract token. */
  oi_change: Record<string, number>;
  oi_since: string | null;
  strikes_shown: number;
}

export interface ProgramContract {
  ts?: string;
  spot: number | null;
  name?: string | null;
  /** "paper" when the contract below is a practice trade. An older server does not say. */
  mode?: string | null;
  held: {
    tsym: string | null;
    side: "CE" | "PE" | null;
    strike: number | null;
    expiry: string | null;
    dte: number | null;
    lots: number | null;
    qty: number;
    entry: number | null;
    live: number | null;
    gain_pct: number | null;
    unrealised: number | null;
    peak_pct: number | null;
    stop: number | null;
    trail_pct?: number | null;
    target_level: number | null;
    spot_entry: number | null;
    greeks: {
      iv: number; delta: number; gamma: number; theta: number; vega: number;
      theta_position: number | null; delta_position: number | null;
    } | null;
  } | null;
  next: {
    expiry: string | null;
    call: { strike: number; trigger: number | null };
    put: { strike: number; trigger: number | null };
  } | null;
}

/** A financial year's real-money F&O P&L for the CA (GET /api/tax). */
export interface TaxTotals {
  trades: number;
  wins: number;
  losses: number;
  gross_profit: number;
  gross_loss: number;
  gross_pnl: number;
  charges: number;
  net_pnl: number;
  /** Sum of each trade's absolute profit or loss (ICAI Guidance Note on Tax Audit, 2022). */
  turnover: number;
  buy_value: number;
  sell_value: number;
}

export interface TaxReport {
  fy: string;
  start: string;
  end: string;
  generated_at: string;
  totals: TaxTotals;
  open_positions: number;
  charges_from_program: number;
  months: (TaxTotals & { month: string })[];
  instalments: { label: string; due: string; cumulative_pct: number; passed: boolean; net_in_window: number; net_to_date: number }[];
  notes: string[];
  years: string[];
}

/** A week's or month's tear sheet (GET /api/tearsheet); the PDF draws the same. */
export interface TearSheet {
  period: "week" | "month";
  label: string;
  start: string;
  end: string;
  name: string;
  summary: ReportPayload["summary"];
  extra: { green_days: number; red_days: number; return_pct: number | null };
  ratios: { days: number; sharpe: number | null; sortino: number | null; few_days: boolean };
}

/** A session NSE holds outside its calendar, such as Muhurat trading (backend/app/special_sessions.py). */
export interface SpecialSession {
  day: string;
  open: string;
  close: string;
  label: string;
}

/** What the exit will do next on the open trade, worked out by the API from the running program's own settings. */
export interface ExitPlanStep {
  key: string;
  label: string;
  at_gain: number;
  at_price: number;
  reached: boolean;
  effect: string;
}
export interface ExitPlan {
  stage: string;
  stop_gain: number;
  stop_price: number;
  locked_in: number;
  peak_gain: number;
  steps: ExitPlanStep[];
  next: ExitPlanStep | null;
  late_tp: { after_min: number; at_gain: number; at_price: number; minutes_left: number; on: boolean } | null;
  index_target_pts?: number | null;
  force_close: string;
  /** Set when lots were added at another price: the rules' gains (`at_gain`) count from this one, while `stop_gain`,
   *  `locked_in` and `peak_gain` are on the average paid. */
  first_price?: number | null;
  /** The trail's distance behind the best price right now, of the entry price (v18: narrows with time). */
  trail_now?: number;
  /** The program's exit settings as the API restated them (v18 adds trail_start and narrow_min). */
  rule?: { trail?: number; trail_start?: number; narrow_min?: number; failed_brk_k?: number; pday_k?: number; pday_min_held?: number };
  /** v19/v20: the NIFTY closes at which the program's index exits sell, from its own ENTER line. */
  nifty?: NiftyExits | null;
}

export interface NiftyLine {
  key: "reverse_breakout" | "failed_breakout" | "previous_day" | string;
  label: string;
  /** NIFTY close that sells: at or below it for a call (`below`), at or above for a put. */
  level: number;
  /** False while the line is not yet watched (v20's level waits 5 minutes). */
  armed: boolean;
  /** Points NIFTY can still move against the trade before the line; null without a live index price. */
  room: number | null;
  below: boolean;
  effect: string;
}

export interface NiftyExits {
  spot: number | null;
  entry_iv: number | null;
  lines: NiftyLine[];
  /** The armed line closest to the market right now. */
  nearest: string | null;
}

export interface ServerProblem { kind: string; level: string; text: string }
export interface HostReport {
  machine: {
    cpu: { cores: number; load_5m: number | null; load_pct: number | null };
    memory: { total_mb: number; used_mb: number; used_pct: number } | null;
    disk: { total_gb: number; free_gb: number; free_pct: number | null } | null;
    storage: { database_mb: number | null; backups_mb: number | null; archive_mb: number | null; research_mb: number | null; programs_mb?: number | null; database_wal_mb?: number | null };
    uptime_hours: number | null;
    warnings: ServerProblem[];
  };
  upkeep: {
    heartbeat: { configured: boolean; last_ok: string | null; last_try: string | null; last_error: string | null };
    close_check: CloseCheck | null;
    angel: { configured: boolean; enabled: boolean };
    journal_keep_days: number;
    backups: {
      backup: { ts: string; file: string; bytes: number; off_machine: string; encrypted?: boolean; age_hours?: number | null } | null;
      restore_test: { ts: string; ok: boolean; detail: string; source?: string | null; age_days?: number | null } | null;
      problems: ServerProblem[];
      recorded: boolean;
    };
  } | null;
  /** Whether algorithm code is encrypted at rest (MERIDIAN_DATA_KEY); absent on an older server. */
  encryption?: {
    key: "ok" | "missing" | "invalid";
    sealed: number;
    plaintext: number;
    unreadable: number;
    problems: ServerProblem[];
  };
}
export interface CloseCheck {
  day: string;
  ran_at: string;
  status: "ok" | "check" | "problem";
  trades: number;
  angel: string | null;
  independent: boolean;
  findings: { level: string; kind: string; text: string }[];
}

export interface RuleReplay { rule: string; exit_time: string; exit: number; reason: string; net: number; decided: boolean; peak_pct: number; hold_min: number }
export interface TradeRules {
  trade_id: number;
  session_date: string;
  tsym: string | null;
  actual: { exit: number | null; reason: string | null; exit_time: string; net: number | null };
  path: { source: string | null; complete: boolean; minutes: number };
  /** Set when lots were added later: what the first ones cost. The rule sets are then not replayed. */
  first_price?: number | null;
  rules: Record<string, RuleReplay>;
}
export interface TradeExecution {
  exit_fill: number; exit_time: string; last_seen: number | null; last_seen_time: string | null; stop_then: number | null;
  minute_close: number | null; vs_last_seen_rs: number | null; vs_minute_close_rs: number | null;
  entry_fill: number | null; entry_minute_close: number | null; entry_vs_minute_close_rs: number | null;
}
export interface TradeGreeksAt {
  iv: number; delta: number; gamma: number; theta: number; vega: number; spot: number;
  delta_position: number | null; theta_position: number | null; dte: number;
}

export interface TradeGreeks {
  entry: TradeGreeksAt | null;
  exit: TradeGreeksAt | null;
  split: { nifty_move: number; time_decay: number; volatility: number; rest: number | null; gross: number | null;
    nifty_points: number; iv_change: number } | null;
}

export interface TradeDetail {
  greeks?: TradeGreeks;
  trade: TradeRow & { net_angel?: number | null; charges_angel?: number | null };
  algo_name: string;
  ticks: { ts: string; premium: number; peak_pct: number | null; stop_price: number | null; spot: number | null }[];
  tick_count: number;
  bars: [string, number, number, number, number, number][] | null;
  bars_source: string | null;
  events: { id: number; ts: string; level: string; source: string; message: string }[];
  fills: { side: string; qty: number; price: number; time: string; order_id: string }[];
  fills_checked: boolean;
  execution: TradeExecution | null;
  rules: TradeRules | null;
}
export interface ResearchRules {
  rules: string[];
  rows: TradeRules[];
  comparable_trades: number;
  recorded_trades: number;
  trades: number;
  totals: Record<string, { net: number; wins: number }>;
  actual_net: number | null;
  enough: boolean;
  note: string;
  /** v18's exits against today's. Absent from control planes older than this field. */
  loss_exits?: LossExits;
}
export interface ResearchExecution {
  exit_vs_last_seen: { trades: number; total_rs: number; average_rs: number | null };
  exit_vs_minute_close: { trades: number; total_rs: number; average_rs: number | null };
  entry_vs_minute_close: { trades: number; total_rs: number; average_rs: number | null };
  by_reason: { reason: string; trades: number; average_rs: number; total_rs: number }[];
  trades_without_a_path: number;
}
export interface ResearchSummary { paths: number; real_money_paths: number; ticks: number; candle_days: number; first_path: string | null; last_path: string | null }
export interface PaperFirst { required: number; paper_sessions: number; live_days: number; ok: boolean; warning: string | null }
