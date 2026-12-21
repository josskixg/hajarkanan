import { env } from '$env/dynamic/public';
import type {
	ApiErrorBody,
	HealthResponse,
	LeaderboardResponse,
	ModelsReloadResponse,
	PipelineRunResponse,
	PublicOverview,
	ScreenerResponse,
	StockDetailResponse,
	SystemStatusResponse,
	TelegramLinkStatus,
	TelegramPairingCode,
	User,
	WatchlistItem,
	WatchlistResponse
} from './types';

export const DEFAULT_API_BASE_URL = 'http://localhost:8080/api/v1';

export function getApiBaseUrl(): string {
	const raw = env.PUBLIC_API_BASE_URL?.trim();
	const base = raw && raw.length > 0 ? raw : DEFAULT_API_BASE_URL;
	return base.replace(/\/+$/, '');
}

export class ApiError extends Error {
	status: number;
	code: string;

	constructor(message: string, status: number, code = 'UNKNOWN_ERROR') {
		super(message);
		this.name = 'ApiError';
		this.status = status;
		this.code = code;
	}
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
	body?: unknown;
	query?: Record<string, string | number | boolean | null | undefined>;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
	const normalizedPath = path.startsWith('/') ? path : `/${path}`;
	const url = `${getApiBaseUrl()}${normalizedPath}`;
	if (!query) return url;
	const params = new URLSearchParams();
	for (const [k, v] of Object.entries(query)) {
		if (v === undefined || v === null || v === '') continue;
		params.set(k, String(v));
	}
	const qs = params.toString();
	return qs ? `${url}?${qs}` : url;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
	const { body, query, headers, ...rest } = options;
	const finalHeaders = new Headers(headers);
	finalHeaders.set('Accept', 'application/json');
	let payload: string | undefined;
	if (body !== undefined) {
		finalHeaders.set('Content-Type', 'application/json');
		payload = JSON.stringify(body);
	}

	let res: Response;
	try {
		res = await fetch(buildUrl(path, query), {
			...rest,
			headers: finalHeaders,
			body: payload,
			credentials: 'include'
		});
	} catch {
		throw new ApiError(
			`Tidak dapat terhubung ke server API (${getApiBaseUrl()}). Pastikan backend Go berjalan.`,
			0,
			'NETWORK_ERROR'
		);
	}

	const contentType = res.headers.get('content-type') ?? '';
	const isJson = contentType.includes('application/json');

	if (!res.ok) {
		let message = `Permintaan gagal (HTTP ${res.status})`;
		let code = `HTTP_${res.status}`;
		if (isJson) {
			try {
				const errBody = (await res.json()) as Partial<ApiErrorBody>;
				if (typeof errBody.error === 'string' && errBody.error.trim()) {
					message = errBody.error;
				}
				if (typeof errBody.code === 'string' && errBody.code.trim()) {
					code = errBody.code;
				}
			} catch {
				// Keep fallback HTTP error message.
			}
		} else {
			try {
				const text = (await res.text()).trim();
				if (text) message = text.slice(0, 240);
			} catch {
				// Keep fallback HTTP error message.
			}
		}
		throw new ApiError(message, res.status, code);
	}

	if (res.status === 204) {
		return undefined as T;
	}

	if (!isJson) {
		throw new ApiError('Respons server bukan JSON yang valid.', res.status, 'INVALID_CONTENT_TYPE');
	}

	return (await res.json()) as T;
}

export interface ScreenerParams {
	q?: string;
	min_value?: number | string;
	sort?: string;
	dir?: 'asc' | 'desc';
	limit?: number;
	offset?: number;
	only_liquid?: boolean;
	only_watched?: boolean;
	date?: string;
}

export const api = {
	health: () => apiRequest<HealthResponse>('/health'),
	publicOverview: () => apiRequest<PublicOverview>('/public/overview'),

	authMe: () => apiRequest<{ user: User }>('/auth/me'),
	login: (email: string, password: string) =>
		apiRequest<{ user: User }>('/auth/login', { method: 'POST', body: { email, password } }),
	register: (email: string, password: string, display_name: string) =>
		apiRequest<{ user: User }>('/auth/register', {
			method: 'POST',
			body: { email, password, display_name }
		}),
	logout: () => apiRequest<{ ok: boolean }>('/auth/logout', { method: 'POST' }),

	screener: (params: ScreenerParams = {}) =>
		apiRequest<ScreenerResponse>('/screener', {
			query: {
				q: params.q,
				min_value: params.min_value,
				sort: params.sort,
				dir: params.dir,
				limit: params.limit,
				offset: params.offset,
				only_liquid: params.only_liquid === undefined ? undefined : String(params.only_liquid),
				only_watched: params.only_watched === undefined ? undefined : String(params.only_watched),
				date: params.date
			}
		}),

	stockDetail: (symbol: string, days = 180) =>
		apiRequest<StockDetailResponse>(`/stocks/${encodeURIComponent(symbol.toUpperCase())}`, {
			query: { days }
		}),

	leaderboard: () => apiRequest<LeaderboardResponse>('/models/leaderboard'),
	status: () => apiRequest<SystemStatusResponse>('/status'),

	watchlist: () => apiRequest<WatchlistResponse>('/watchlist'),
	addWatchlist: (symbol: string, notes?: string) =>
		apiRequest<{ item: WatchlistItem }>('/watchlist', {
			method: 'POST',
			body: notes && notes.trim() ? { symbol: symbol.toUpperCase().trim(), notes: notes.trim() } : { symbol: symbol.toUpperCase().trim() }
		}),
	removeWatchlist: (symbol: string) =>
		apiRequest<{ ok: boolean }>(`/watchlist/${encodeURIComponent(symbol.toUpperCase())}`, {
			method: 'DELETE'
		}),

	telegramLink: () => apiRequest<TelegramLinkStatus>('/telegram/link'),
	telegramPairingCode: () =>
		apiRequest<TelegramPairingCode>('/telegram/pairing-code', { method: 'POST' }),
	telegramUnlink: () => apiRequest<{ ok: boolean }>('/telegram/link', { method: 'DELETE' }),
	telegramPreferences: (alerts_enabled: boolean) =>
		apiRequest<{ alerts_enabled: boolean }>('/telegram/preferences', {
			method: 'PATCH',
			body: { alerts_enabled }
		}),

	adminRunPipeline: () => apiRequest<PipelineRunResponse>('/admin/pipeline/run', { method: 'POST' }),
	adminReloadModels: () => apiRequest<ModelsReloadResponse>('/admin/models/reload', { method: 'POST' })
};
