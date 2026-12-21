export interface User {
	id: string | number;
	email: string;
	display_name: string;
	role: 'user' | 'admin' | string;
	created_at?: string;
}

export interface ApiErrorBody {
	error: string;
	code?: string;
}

export interface HealthResponse {
	status: string;
	time_wib: string;
	db_ok: boolean;
	snapshot_loaded: boolean;
	onnx_status: string;
}

export interface ModelMetrics {
	auc?: number | null;
	ic?: number | null;
	rmse?: number | null;
	total_return?: number | null;
	cagr?: number | null;
	sharpe?: number | null;
	max_drawdown?: number | null;
	win_rate?: number | null;
	profit_factor?: number | null;
	trades?: number | null;
	[key: string]: number | string | null | undefined;
}

export interface ActiveModel {
	id: string;
	name: string;
	target: string;
	task_type: 'classification' | 'regression' | 'ranking' | 'anomaly' | string;
	algorithm: string;
	version?: string;
	trained_at?: string;
	onnx_file?: string;
	golden_file?: string;
	opset?: number;
	feature_names?: string[];
	output_kind?: string;
	score_direction?: 'higher_better' | 'lower_better' | string;
	metrics?: ModelMetrics;
}

export interface StockRow {
	symbol: string;
	date: string;
	open: number | null;
	high: number | null;
	low: number | null;
	close: number | null;
	adj_close?: number | null;
	change_pct: number | null;
	volume: number | null;
	value_idr: number | null;
	median_value_20d: number | null;
	frequency?: number | null;
	foreign_buy?: number | null;
	foreign_sell?: number | null;
	foreign_net?: number | null;
	foreign_available: boolean;
	frequency_available: boolean;
	is_suspended: boolean;
	in_liquid_universe: boolean;
	composite_score?: number | null;
	scores?: Record<string, number | null>;
	signal?: string | null;
	anomaly_flag?: boolean;
	anomaly_score?: number | null;
	watched?: boolean;
	features?: Record<string, number | string | boolean | null>;
}

export interface StockBar {
	date: string;
	open: number;
	high: number;
	low: number;
	close: number;
	adj_close?: number | null;
	volume: number;
	value_idr: number;
	frequency?: number | null;
	foreign_buy?: number | null;
	foreign_sell?: number | null;
	foreign_net?: number | null;
	foreign_available: boolean;
	frequency_available: boolean;
	is_suspended: boolean;
	in_liquid_universe: boolean;
	median_value_20d?: number | null;
}

export interface BacktestSummary {
	model_id?: string;
	model_name?: string;
	algorithm?: string;
	target?: string;
	total_return?: number | null;
	cagr?: number | null;
	sharpe?: number | null;
	max_drawdown?: number | null;
	win_rate?: number | null;
	profit_factor?: number | null;
	trades?: number | null;
	auc?: number | null;
	ic?: number | null;
	train_range?: string;
	test_range?: string;
	[key: string]: number | string | null | undefined;
}

export interface PublicOverview {
	as_of_date: string | null;
	liquid_symbols_count: number;
	total_symbols_count: number;
	total_rows: number;
	foreign_available_pct: number;
	frequency_available_pct: number;
	active_models_count: number;
	sample_top_signals: StockRow[];
	onnx_status: string;
	data_warnings: string[];
	backtest_summary: BacktestSummary | null;
}

export interface ScreenerResponse {
	as_of_date: string | null;
	total: number;
	items: StockRow[];
	available_dates: string[];
	model_ids: string[];
	active_models: ActiveModel[];
}

export interface StockDetailResponse {
	symbol: string;
	as_of_date: string | null;
	latest: StockRow | null;
	bars: StockBar[];
	watched: boolean;
	active_models?: ActiveModel[];
}

export interface BacktestAssumptions {
	buy_fee: number;
	sell_fee: number;
	lot_size: number;
	tick_size_rules: string;
	ara_arb_filtered: boolean;
	cv_method: string;
}

export interface FoldResult {
	fold: number;
	train_end: string;
	test_start: string;
	test_end: string;
	score: number | null;
	metric_name: string;
	return_pct: number | null;
	trades: number | null;
}

export interface EquityPoint {
	date: string;
	equity: number;
	benchmark: number | null;
}

export interface ModelExperiment {
	id: string;
	name: string;
	target: string;
	task_type: string;
	algorithm: string;
	is_active: boolean;
	trained_at: string;
	train_range: string;
	test_range: string;
	metrics: ModelMetrics;
	folds: FoldResult[];
	equity_curve: EquityPoint[];
}

export interface LeaderboardResponse {
	updated_at: string | null;
	backtest_assumptions: BacktestAssumptions | null;
	active_models: ActiveModel[];
	experiments: ModelExperiment[];
}

export interface PipelineSource {
	name: string;
	status: string;
	last_checked: string;
	detail: string;
}

export interface PipelineStatus {
	generated_at?: string | null;
	last_step?: string | null;
	as_of_date?: string | null;
	date_min?: string | null;
	date_max?: string | null;
	total_symbols?: number;
	liquid_symbols?: number;
	total_rows?: number;
	liquid_rows?: number;
	min_median_value_idr?: number;
	liquidity_window_days?: number;
	foreign_available_pct?: number;
	frequency_available_pct?: number;
	sources?: PipelineSource[];
	warnings?: string[];
}

export interface OnnxModelStatus {
	id: string;
	name?: string;
	algorithm?: string;
	target?: string;
	task_type?: string;
	loaded?: boolean;
	parity_ok?: boolean | null;
	max_abs_diff?: number | null;
	tolerance?: number | null;
	golden_samples?: number | null;
	error?: string | null;
}

export interface OnnxStatus {
	status: string;
	runtime_lib?: string | null;
	detail?: string | null;
	error?: string | null;
	manifest_updated_at?: string | null;
	loaded_count?: number;
	models?: OnnxModelStatus[];
	parity_checked?: boolean | null;
	parity_ok?: boolean | null;
	[key: string]: unknown;
}

export interface SchedulerStatus {
	enabled: boolean;
	time_wib?: string | null;
	running?: boolean;
	last_run_at?: string | null;
	last_status?: string | null;
	last_error?: string | null;
	next_run_wib?: string | null;
	[key: string]: unknown;
}

export interface TelegramSystemStatus {
	configured?: boolean;
	running?: boolean;
	bot_username?: string | null;
	linked_users_count?: number;
	detail?: string | null;
	[key: string]: unknown;
}

export interface SystemStatusResponse {
	pipeline: PipelineStatus | null;
	onnx: OnnxStatus | null;
	scheduler: SchedulerStatus | null;
	telegram: TelegramSystemStatus | null;
}

export interface WatchlistItem {
	symbol: string;
	notes: string;
	created_at: string;
	latest: StockRow | null;
}

export interface WatchlistResponse {
	items: WatchlistItem[];
}

export interface TelegramLinkStatus {
	linked: boolean;
	chat_id_masked: string | null;
	username: string | null;
	linked_at: string | null;
	alerts_enabled: boolean;
	bot_username: string | null;
}

export interface TelegramPairingCode {
	code: string;
	expires_at: string;
	bot_username: string | null;
}

export interface PipelineRunResponse {
	started: boolean;
	job?: {
		id?: string;
		status?: string;
		started_at?: string;
		[key: string]: unknown;
	};
}

export interface ModelsReloadResponse {
	reloaded: boolean;
	onnx: OnnxStatus;
}
