import type { StockBar } from '$lib/types';

export interface TradeLevels {
	entry: number;
	bep: number;
	sl: number;
	tp1: number;
	tp2: number;
}

export interface TradePlanMetrics {
	entry: number;
	bep: number;
	sl: number;
	tp1: number;
	tp2: number;
	arb: number;
	ara: number;
	tick: number;
	atr14: number | null;
	lots: number;
	shares: number;
	costIdr: number;
	leftoverIdr: number;
	riskIdr: number;
	rewardTp1Idr: number;
	rewardTp2Idr: number;
	netSlPct: number;
	netTp1Pct: number;
	netTp2Pct: number;
	rr1: number;
	rr2: number;
}

export function beiTickSize(price: number): number {
	if (price < 200) return 1;
	if (price < 500) return 2;
	if (price < 2000) return 5;
	if (price < 5000) return 10;
	return 25;
}

export function roundBeiTick(price: number, mode: 'nearest' | 'down' | 'up' = 'nearest'): number {
	if (!Number.isFinite(price) || price <= 0) return 1;
	const tick = beiTickSize(price);
	let r =
		mode === 'down'
			? Math.floor(price / tick + 1e-9) * tick
			: mode === 'up'
				? Math.ceil(price / tick - 1e-9) * tick
				: Math.round(price / tick) * tick;
	if (r <= 0) return 1;
	const nt = beiTickSize(r);
	if (r % nt !== 0) {
		r =
			mode === 'down'
				? Math.floor(r / nt) * nt
				: mode === 'up'
					? Math.ceil(r / nt) * nt
					: Math.round(r / nt) * nt;
	}
	return r;
}

export function beiAraArb(prevClose: number): { arb: number; ara: number } {
	const band = prevClose <= 200 ? 0.35 : prevClose <= 5000 ? 0.25 : 0.2;
	return {
		arb: roundBeiTick(Math.max(1, prevClose * (1 - band)), 'up'),
		ara: roundBeiTick(prevClose * (1 + band), 'down')
	};
}

export function computeAtr14(bars: StockBar[]): number | null {
	if (bars.length < 2) return null;
	const tail = bars.slice(-30);
	const trs: number[] = [];
	for (let i = 1; i < tail.length; i++) {
		const cur = tail[i];
		const prev = tail[i - 1];
		const tr = Math.max(
			cur.high - cur.low,
			Math.abs(cur.high - prev.close),
			Math.abs(cur.low - prev.close)
		);
		if (Number.isFinite(tr) && tr >= 0) trs.push(tr);
	}
	if (trs.length === 0) return null;
	const slice = trs.slice(-14);
	return slice.reduce((acc, v) => acc + v, 0) / slice.length;
}

export function defaultTradeLevels(
	refPrice: number,
	atr14: number | null,
	buyFee = 0.0015,
	sellFee = 0.0025
): TradeLevels {
	const entry = roundBeiTick(refPrice, 'nearest');
	const tick = beiTickSize(entry);
	const { arb, ara } = beiAraArb(entry);
	const rawSl = atr14 && atr14 > 0 ? atr14 * 1.1 : entry * 0.03;
	const slDist = Math.min(Math.max(rawSl, entry * 0.015), entry * 0.06);
	let sl = roundBeiTick(Math.max(arb, entry - slDist), 'down');
	if (sl >= entry) sl = roundBeiTick(Math.max(1, entry - tick), 'down');
	const bep = roundBeiTick((entry * (1 + buyFee)) / Math.max(1e-6, 1 - sellFee), 'up');
	const risk = Math.max(tick, entry - sl);
	let tp1 = Math.min(ara, roundBeiTick(Math.min(ara, entry + risk * 1.5), 'up'));
	if (tp1 <= bep && bep + tick <= ara) tp1 = Math.min(ara, roundBeiTick(bep + tick, 'up'));
	const tp2 = Math.min(ara, roundBeiTick(Math.max(entry + risk * 2.5, tp1 + tick), 'up'));
	return { entry, bep, sl, tp1, tp2 };
}

export function calcTradePlanMetrics(
	levels: TradeLevels,
	capitalIdr: number,
	buyFee = 0.0015,
	sellFee = 0.0025,
	atr14: number | null = null
): TradePlanMetrics {
	const entry = Math.max(1, levels.entry);
	const bep = roundBeiTick((entry * (1 + buyFee)) / Math.max(1e-6, 1 - sellFee), 'up');
	const { arb, ara } = beiAraArb(entry);
	const lotCost = entry * 100 * (1 + buyFee);
	const lots = lotCost > 0 ? Math.floor(Math.max(0, capitalIdr) / lotCost) : 0;
	const shares = lots * 100;
	const costIdr = shares * entry * (1 + buyFee);
	const pnl = (px: number) => shares * px * (1 - sellFee) - costIdr;
	const netPct = (px: number) => ((px * (1 - sellFee)) / (entry * (1 + buyFee)) - 1) * 100;
	const netSlPct = netPct(levels.sl);
	const netTp1Pct = netPct(levels.tp1);
	const netTp2Pct = netPct(levels.tp2);
	const denom = Math.abs(Math.min(-1e-6, netSlPct));
	return {
		entry,
		bep,
		sl: levels.sl,
		tp1: levels.tp1,
		tp2: levels.tp2,
		arb,
		ara,
		tick: beiTickSize(entry),
		atr14,
		lots,
		shares,
		costIdr: Math.round(costIdr),
		leftoverIdr: Math.round(Math.max(0, capitalIdr) - costIdr),
		riskIdr: Math.round(pnl(levels.sl)),
		rewardTp1Idr: Math.round(pnl(levels.tp1)),
		rewardTp2Idr: Math.round(pnl(levels.tp2)),
		netSlPct,
		netTp1Pct,
		netTp2Pct,
		rr1: netTp1Pct > 0 ? netTp1Pct / denom : 0,
		rr2: netTp2Pct > 0 ? netTp2Pct / denom : 0
	};
}
