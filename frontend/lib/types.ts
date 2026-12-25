export interface Account {
  id: string;
  name: string;
  raw_name?: string | null;
  display_name?: string | null;
  is_hidden?: boolean;
  number: string;
  institution_name: string;
  broker_name: string;
  total_value: number;
  cash_value: number;
  authorization_id: string;
  connection_type?: string;
  tradable?: boolean;
  disabled?: boolean;
}

export interface AccountPreference {
  account_id: string;
  display_name: string | null;
  is_hidden: boolean;
  updated_at: string | null;
}

export interface Position {
  ticker: string;
  description: string;
  asset_type: "stock" | "etf" | "option" | "adr" | "crypto" | "cash" | "other";
  units: number;
  price: number;
  market_value: number;
  average_purchase_price: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  account_id: string;
  account_name: string;
  broker_name?: string | null;
  // Option fields
  option_type: string | null;
  strike_price: number | null;
  expiry_date: string | null;
  days_to_expiry: number | null;
  // Phase 2 enrichment
  pe_ratio: number | null;
  ps_ratio: number | null;
  revenue_growth: number | null;  // YoY %, e.g. 6.4 = +6.4%
  week_52_high: number | null;
  week_52_low: number | null;
  rsi: number | null;
  sector: string | null;
  industry: string | null;
  market_cap: number | null;
  prev_close: number | null;
  day_change_pct: number | null;
  one_week_change: number | null;
  one_month_change: number | null;
  one_year_change: number | null;
  // Phase 3 user data
  group_id: string | null;
  group_name: string | null;
  group_color: string | null;
  note: string | null;
  comment: string | null;
  earned_premium: number | null;
}

export interface PortfolioResponse {
  account_id: string;
  account_name: string;
  broker_name?: string | null;
  positions: Position[];
  total_market_value: number;
  total_unrealized_pnl: number;
  position_count: number;
  last_updated: string;
}

export interface BrokerConnection {
  id: string;
  authorization_id: string;
  broker_slug: string;
  broker_name: string;
  status: string;
  connection_type: string;
  allows_trading: boolean;
  connected_at: string;
}

export interface DirectProviderStatus {
  provider: string;
  display_name: string;
  enabled: boolean;
  configured: boolean;
  authenticated: boolean;
  tradable: boolean;
  account_count: number;
  accounts: string[];
  last_error: string | null;
  api_type: string;
  // Robinhood specific
  cred_path?: string;
  // Schwab specific
  needs_reauth?: boolean;
  refresh_expires_in_hours?: number | null;
  refresh_expires_at?: string | null;
  callback_url?: string;
  app_key_masked?: string;
}

export interface DirectBrokersStatus {
  active_providers: string[];
  providers: Record<string, DirectProviderStatus>;
}

export interface AuthStatus {
  id: string;
  username: string;
  snaptrade_user_id: string;
  broker_count: number;
}

export interface Order {
  id: string;
  ticker: string;
  description: string;
  asset_type: string;
  action: "BUY" | "SELL" | string;
  order_type: string;
  status: string;
  total_quantity: number;
  filled_quantity: number;
  execution_price: number | null;
  limit_price: number | null;
  total_value: number | null;
  time_placed: string | null;
  time_executed: string | null;
  account_id: string;
  account_name: string;
  broker_name?: string | null;
  option_type: string | null;
  strike_price: number | null;
  expiry_date: string | null;
}

export interface Note {
  id: string;
  ticker: string;
  account_id: string | null;
  note_text: string | null;
  comment: string | null;
  updated_at: string;
}

export interface HistoricalBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  rsi: number | null;
}

export interface PositionSnapshot {
  date: string;
  market_value: number;
  unrealized_pnl: number;
  close: number | null;
}

export interface ValuationBar {
  date: string;
  price: number | null;
  pe: number | null;
  ps: number | null;
  ttm_revenue: number | null;
  ttm_ni: number | null;
}

export interface GrowthBar {
  quarter: string;
  end_date: string;
  revenue: number;
  ni: number;
  revenue_growth: number | null;
  ni_growth: number | null;
}

export interface NetWorthBar {
  date: string;
  total_value: number;
  total_pnl: number;
}

export interface Group {
  id: string;
  name: string;
  color: string;
  description: string | null;
  created_at: string;
  tickers: string[];
}

export interface TradeSide {
  count: number;
  avg_price: number;
  total_qty: number;
}

export interface TickerTradeStats {
  buys?: TradeSide | null;
  sells?: TradeSide | null;
}

export interface TradeStatsResponse {
  n: number;
  stats: Record<string, TickerTradeStats>;
}

// ── Central Trading Desk ────────────────────────────────────────────────────

export interface TradingSettings {
  dry_run_mode: boolean;
  max_order_notional: number;
  require_confirmation: boolean;
  allow_extended_hours: boolean;
  updated_at: string | null;
}

export interface Quote {
  symbol: string;
  last_price: number;
  bid: number | null;
  ask: number | null;
  previous_close: number | null;
  change: number | null;
  change_pct: number | null;
  source: string;
  timestamp: string;
}

export interface EquityOrderRequest {
  account_id: string;
  symbol: string;
  side: "BUY" | "SELL";
  order_type: "market" | "limit" | "stop" | "stop_limit";
  quantity: number;
  limit_price?: number | null;
  stop_price?: number | null;
  time_in_force: "day" | "gtc";
  extended_hours: boolean;
}

export interface ReplaceOrderRequest {
  symbol: string;
  side: "BUY" | "SELL";
  order_type: "market" | "limit" | "stop" | "stop_limit";
  quantity: number;
  limit_price?: number | null;
  stop_price?: number | null;
  time_in_force: "day" | "gtc";
  extended_hours: boolean;
}

export interface OrderPreview {
  valid: boolean;
  dry_run: boolean;
  account_id: string;
  account_name: string;
  broker_name: string;
  account_tradable: boolean;
  symbol: string;
  side: string;
  order_type: string;
  quantity: number;
  limit_price: number | null;
  stop_price: number | null;
  time_in_force: string;
  extended_hours: boolean;
  reference_price: number | null;
  estimated_notional: number | null;
  max_order_notional: number;
  quote: Quote | null;
  warnings: string[];
  blocking_errors: string[];
}

export interface WorkingOrder {
  id: string;
  order_id: string;
  broker_name: string;
  account_id: string;
  account_name: string;
  ticker: string;
  asset_type: string;
  side: string;
  order_type: string;
  quantity: number;
  filled_quantity: number;
  limit_price: number | null;
  stop_price: number | null;
  average_price: number | null;
  net_amount: number | null;
  time_in_force: string;
  extended_hours: boolean;
  state: string;
  raw_state: string | null;
  dry_run: boolean;
  created_at: string | null;
  updated_at: string | null;
  cancelable: boolean;
  replaceable: boolean;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string | null;
  action: string;
  broker_name: string;
  account_id: string;
  account_name: string;
  symbol: string | null;
  side: string | null;
  order_type: string | null;
  quantity: number | null;
  limit_price: number | null;
  stop_price: number | null;
  time_in_force: string | null;
  estimated_notional: number | null;
  dry_run: boolean;
  broker_order_id: string | null;
  status: string;
  message: string | null;
}

// ── Recurring Buys (Robinhood native + Schwab software-scheduled) ───────────

export interface RecurringSchedule {
  id: string;
  broker_name: string;
  account_id: string;
  account_name: string;
  ticker: string;
  instrument_id: string | null;
  state: "active" | "paused" | "canceled" | string;
  frequency: "daily" | "weekly" | "biweekly" | "monthly" | string;
  amount: number;
  source_of_funds: string;
  start_date: string | null;
  next_investment_date: string | null;
  total_invested: number;
  total_purchased_quantity: number | null;
  paused_reason: string | null;
  updated_at: string | null;
  dry_run: boolean;
  execution_mode?: "broker" | "software" | string;
  carryover_amount?: number;
  last_executed_date?: string | null;
  last_error?: string | null;
}

export interface RecurringCreateRequest {
  account_id: string;
  symbol: string;
  amount: number;
  frequency: "daily" | "weekly" | "biweekly" | "monthly";
  start_date?: string | null;
  source_of_funds?: string;
}

export interface RecurringUpdateRequest {
  state?: "active" | "paused";
  amount?: number;
  frequency?: "daily" | "weekly" | "biweekly" | "monthly";
  account_id?: string;
  symbol?: string;
}

// ── Opportunities / Signals ─────────────────────────────────────────────────

export interface OpportunityItem {
  ticker: string;
  description: string;
  asset_type: string;
  primary_account_id: string;
  accounts: string[];
  units: number;
  price: number;
  market_value: number;
  portfolio_weight_pct: number;
  average_cost: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;

  rsi: number | null;
  week_52_low: number | null;
  week_52_high: number | null;
  drawdown_pct: number | null;
  range_52w_pct: number | null;
  one_month_change: number | null;
  one_year_change: number | null;

  pe_current: number | null;
  pe_median: number | null;
  pe_min: number | null;
  pe_max: number | null;
  pe_percentile: number | null;

  ps_current: number | null;
  ps_median: number | null;
  ps_min: number | null;
  ps_max: number | null;
  ps_percentile: number | null;

  val_percentile: number | null;
  valuation_days: number;

  revenue_growth_pct: number | null;
  ni_growth_pct: number | null;
  financials_improving: boolean;

  avg_recent_buy: number | null;
  vs_recent_buy_pct: number | null;

  signal: "dislocation" | "accumulate" | "trim" | "hold" | string;
  dislocation_flag: boolean;
  accumulate_score: number;
  trim_score: number;
  reasons: string[];
}

export interface SignalsResponse {
  lookback_days: number;
  total_portfolio_value: number;
  analyzed_count: number;
  dislocation_count: number;
  accumulate_count: number;
  trim_count: number;
  hold_count: number;
  items: OpportunityItem[];
}
