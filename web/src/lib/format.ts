export const EMPTY_DISPLAY = '—';

const nfInt = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 });
const nfDec1 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nfDec2 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nfDec3 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 3, maximumFractionDigits: 3 });

export function isFiniteNumber(v: unknown): v is number {
	return typeof v === 'number' && Number.isFinite(v);
}

/**
 * Formats share price in IDR (e.g. `Rp 9.600`).
 */
export function formatRupiahPrice(value: number | null | undefined): string {
	if (!isFiniteNumber(value)) return EMPTY_DISPLAY;
	return `Rp ${nfInt.format(Math.round(value))}`;
}

/**
 * Formats large transaction value in IDR using Indonesian abbreviations:
 * T = Triliun (1e12), M = Miliar (1e9), Jt = Juta (1e6).
 */
export function formatRupiahCompact(value: number | null | undefined, withSign = false): string {
	if (!isFiniteNumber(value)) return EMPTY_DISPLAY;
	const abs = Math.abs(value);
	const sign = value < 0 ? '-' : withSign && value > 0 ? '+' : '';
	if (abs >= 1e12) return `${sign}Rp ${nfDec2.format(abs / 1e12)} T`;
	if (abs >= 1e9) return `${sign}Rp ${nfDec2.format(abs / 1e9)} M`;
	if (abs >= 1e6) return `${sign}Rp ${nfDec1.format(abs / 1e6)} Jt`;
	if (abs >= 1e3) return `${sign}Rp ${nfInt.format(Math.round(abs))}`;
	return `${sign}Rp ${nfInt.format(Math.round(abs))}`;
}

/**
 * Formats percentage value. When `isRatio` is true, multiplies input by 100 first
 * (e.g. 0.32 -> +32,00%).
 */
export function formatPct(
	value: number | null | undefined,
	options: { isRatio?: boolean; withSign?: boolean; decimals?: 1 | 2 } = {}
): string {
	if (!isFiniteNumber(value)) return EMPTY_DISPLAY;
	const { isRatio = false, withSign = false, decimals = 2 } = options;
	const pct = isRatio ? value * 100 : value;
	const fmt = decimals === 1 ? nfDec1 : nfDec2;
	const sign = withSign && pct > 0 ? '+' : '';
	return `${sign}${fmt.format(pct)}%`;
}

export function formatNumber(value: number | null | undefined, decimals = 2): string {
	if (!isFiniteNumber(value)) return EMPTY_DISPLAY;
	if (decimals === 0) return nfInt.format(Math.round(value));
	if (decimals === 1) return nfDec1.format(value);
	if (decimals === 2) return nfDec2.format(value);
	if (decimals === 3) return nfDec3.format(value);
	return new Intl.NumberFormat('id-ID', {
		minimumFractionDigits: decimals,
		maximumFractionDigits: decimals
	}).format(value);
}

export function formatVolume(shares: number | null | undefined): string {
	if (!isFiniteNumber(shares)) return EMPTY_DISPLAY;
	const abs = Math.abs(shares);
	const sign = shares < 0 ? '-' : '';
	if (abs >= 1e9) return `${sign}${nfDec2.format(abs / 1e9)} M`;
	if (abs >= 1e6) return `${sign}${nfDec2.format(abs / 1e6)} Jt`;
	if (abs >= 1e3) return `${sign}${nfDec1.format(abs / 1e3)} Rb`;
	return `${sign}${nfInt.format(Math.round(abs))}`;
}

export function formatLot(shares: number | null | undefined, lotSize = 100): string {
	if (!isFiniteNumber(shares)) return EMPTY_DISPLAY;
	const lots = shares / lotSize;
	return `${formatVolume(lots)} lot`;
}

export function formatScore(value: number | null | undefined, decimals = 3): string {
	if (!isFiniteNumber(value)) return EMPTY_DISPLAY;
	return formatNumber(value, decimals);
}

const dtfDateID = new Intl.DateTimeFormat('id-ID', {
	day: '2-digit',
	month: 'short',
	year: 'numeric',
	timeZone: 'Asia/Jakarta'
});

const dtfDateShortID = new Intl.DateTimeFormat('id-ID', {
	day: '2-digit',
	month: 'short',
	timeZone: 'Asia/Jakarta'
});

const dtfDateTimeWIB = new Intl.DateTimeFormat('id-ID', {
	day: '2-digit',
	month: 'short',
	year: 'numeric',
	hour: '2-digit',
	minute: '2-digit',
	hour12: false,
	timeZone: 'Asia/Jakarta'
});

function parseDateSafe(input: string | null | undefined): Date | null {
	if (!input) return null;
	// Treat YYYY-MM-DD as UTC noon to avoid timezone day-shift in WIB.
	const dateOnlyMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(input.trim());
	if (dateOnlyMatch) {
		const y = Number(dateOnlyMatch[1]);
		const m = Number(dateOnlyMatch[2]);
		const d = Number(dateOnlyMatch[3]);
		return new Date(Date.UTC(y, m - 1, d, 5, 0, 0));
	}
	const parsed = new Date(input);
	return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatDateID(input: string | null | undefined): string {
	const d = parseDateSafe(input);
	if (!d) return EMPTY_DISPLAY;
	return dtfDateID.format(d);
}

export function formatDateShortID(input: string | null | undefined): string {
	const d = parseDateSafe(input);
	if (!d) return EMPTY_DISPLAY;
	return dtfDateShortID.format(d);
}

export function formatDateTimeWIB(input: string | null | undefined): string {
	const d = parseDateSafe(input);
	if (!d) return EMPTY_DISPLAY;
	return `${dtfDateTimeWIB.format(d).replace(/\./g, ':')} WIB`;
}

export function humanizeFeatureName(key: string): string {
	return key
		.replace(/^ret_(\d+)d$/, 'Return $1H')
		.replace(/^vol_(\d+)d$/, 'Volatilitas $1H')
		.replace(/^rsi_(\d+)$/, 'RSI ($1)')
		.replace(/_/g, ' ')
		.replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatFeatureValue(value: unknown): string {
	if (value === null || value === undefined) return EMPTY_DISPLAY;
	if (typeof value === 'boolean') return value ? 'Ya' : 'Tidak';
	if (typeof value === 'number') {
		if (!Number.isFinite(value)) return EMPTY_DISPLAY;
		if (Math.abs(value) >= 1e9) return formatRupiahCompact(value);
		if (Math.abs(value) >= 1000) return formatNumber(value, 1);
		if (Math.abs(value) < 0.001 && value !== 0) return value.toExponential(2);
		return formatNumber(value, 4);
	}
	return String(value);
}

export function labelTaskType(taskType: string | undefined): string {
	switch ((taskType ?? '').toLowerCase()) {
		case 'classification':
			return 'Klasifikasi';
		case 'regression':
			return 'Regresi';
		case 'ranking':
			return 'Peringkat';
		case 'anomaly':
			return 'Anomali';
		default:
			return taskType || EMPTY_DISPLAY;
	}
}

export function labelCvMethod(method: string | undefined): string {
	switch ((method ?? '').toLowerCase()) {
		case 'purged_walk_forward':
			return 'Purged Walk-Forward CV';
		case 'walk_forward':
			return 'Walk-Forward CV';
		default:
			return method || EMPTY_DISPLAY;
	}
}

export function labelSignalText(signal: string | null | undefined): string {
	if (!signal) return EMPTY_DISPLAY;
	const s = signal.toLowerCase();
	if (s.includes('strong_buy') || s === 'bullish_strong') return 'Kuat Positif';
	if (s.includes('buy') || s.includes('haka') || s.includes('bull')) return 'Akumulasi / Positif';
	if (s.includes('strong_sell') || s === 'bearish_strong') return 'Kuat Negatif';
	if (s.includes('sell') || s.includes('dist') || s.includes('bear')) return 'Distribusi / Negatif';
	if (s.includes('anom')) return 'Anomali Volume';
	if (s.includes('neutral') || s.includes('hold') || s.includes('netral')) return 'Netral';
	return signal.replace(/_/g, ' ');
}
