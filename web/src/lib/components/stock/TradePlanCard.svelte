<script lang="ts">
	import type { TradeLevels } from '$lib/tradePlan';
	import { calcTradePlanMetrics } from '$lib/tradePlan';
	import { formatNumber, formatPct, formatRupiahCompact, formatRupiahPrice } from '$lib/format';
	import { ExternalLink, RotateCcw } from 'lucide-svelte';

	interface Props {
		symbol: string;
		levels: TradeLevels;
		atr14: number | null;
		capitalIdr: number;
		showOverlay: boolean;
		onUpdate: (next: TradeLevels) => void;
		onCapitalChange: (cap: number) => void;
		onToggleOverlay: () => void;
		onReset: () => void;
	}

	let {
		symbol,
		levels,
		atr14,
		capitalIdr,
		showOverlay,
		onUpdate,
		onCapitalChange,
		onToggleOverlay,
		onReset
	}: Props = $props();

	let buyFeePct = $state(0.15);
	let sellFeePct = $state(0.25);

	const m = $derived(
		calcTradePlanMetrics(levels, capitalIdr, buyFeePct / 100, sellFeePct / 100, atr14)
	);

	function patch(field: keyof TradeLevels, raw: string) {
		const v = Number(raw);
		if (Number.isFinite(v) && v > 0) {
			onUpdate({ ...levels, [field]: v });
		}
	}
</script>

<div class="panel p-4 sm:p-5 space-y-3">
	<div class="flex flex-wrap items-center justify-between gap-2">
		<div>
			<h2 class="text-sm font-semibold text-ink">Trade Plan (Entry / SL / TP)</h2>
			<p class="text-[11px] text-ink-muted">
				Template risiko ATR-14 fraksi BEI (ASSUMED), bukan prediksi harga eksak model.
			</p>
		</div>
		<div class="flex flex-wrap items-center gap-2">
			<button
				type="button"
				onclick={onToggleOverlay}
				class="btn-secondary py-1 text-[11px] {showOverlay ? 'border-emerald/50 text-emerald' : ''}"
			>
				{showOverlay ? 'Overlay Chart: ON' : 'Overlay Chart: OFF'}
			</button>
			<button type="button" onclick={onReset} class="btn-secondary py-1 text-[11px]">
				<RotateCcw class="h-3 w-3" />
				<span>Reset ATR-14</span>
			</button>
			<a
				href="https://www.tradingview.com/chart/?symbol=IDX%3A{encodeURIComponent(symbol)}"
				target="_blank"
				rel="noopener noreferrer"
				class="btn-secondary py-1 text-[11px]"
			>
				<ExternalLink class="h-3 w-3" />
				<span>TradingView IDX:{symbol}</span>
			</a>
		</div>
	</div>

	<div class="grid gap-3 sm:grid-cols-4 lg:grid-cols-7">
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Modal Slot (Rp)</span>
			<input
				type="number"
				step="100000"
				min="10000"
				value={capitalIdr}
				oninput={(e) => {
					const v = Number((e.currentTarget as HTMLInputElement).value);
					if (Number.isFinite(v) && v >= 0) onCapitalChange(v);
				}}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-ink"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Entry At</span>
			<input
				type="number"
				value={levels.entry}
				oninput={(e) => patch('entry', (e.currentTarget as HTMLInputElement).value)}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-ink"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Stop Loss</span>
			<input
				type="number"
				value={levels.sl}
				oninput={(e) => patch('sl', (e.currentTarget as HTMLInputElement).value)}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-rose"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Target TP1</span>
			<input
				type="number"
				value={levels.tp1}
				oninput={(e) => patch('tp1', (e.currentTarget as HTMLInputElement).value)}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-emerald"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Target TP2</span>
			<input
				type="number"
				value={levels.tp2}
				oninput={(e) => patch('tp2', (e.currentTarget as HTMLInputElement).value)}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-emerald"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Fee Beli (%)</span>
			<input
				type="number"
				step="0.01"
				min="0"
				bind:value={buyFeePct}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-ink"
			/>
		</label>
		<label class="space-y-1 text-[11px] text-ink-muted">
			<span>Fee Jual (%)</span>
			<input
				type="number"
				step="0.01"
				min="0"
				bind:value={sellFeePct}
				class="w-full rounded-md border border-hairline-strong bg-canvas px-2 py-1 font-num text-xs text-ink"
			/>
		</label>
	</div>

	<div class="grid gap-2.5 sm:grid-cols-3 lg:grid-cols-6 text-xs font-num">
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">Ukuran Posisi</div>
			<div class="font-semibold text-ink">{m.lots} lot ({formatNumber(m.shares, 0)} lbr)</div>
			<div class="text-[10.5px] text-ink-secondary">Sisa {formatRupiahCompact(m.leftoverIdr)}</div>
		</div>
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">BEP (+Fee RT)</div>
			<div class="font-semibold text-amber">{formatRupiahPrice(m.bep)}</div>
			<div class="text-[10.5px] text-ink-secondary">Tick Rp {m.tick}</div>
		</div>
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">Risk @ SL</div>
			<div class="font-semibold text-rose">{formatRupiahCompact(m.riskIdr, true)}</div>
			<div class="text-[10.5px] text-rose">{formatPct(m.netSlPct, { withSign: true })}</div>
		</div>
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">Target @ TP1</div>
			<div class="font-semibold text-emerald">{formatRupiahCompact(m.rewardTp1Idr, true)}</div>
			<div class="text-[10.5px] text-emerald">{formatPct(m.netTp1Pct, { withSign: true })}</div>
		</div>
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">Target @ TP2</div>
			<div class="font-semibold text-emerald">{formatRupiahCompact(m.rewardTp2Idr, true)}</div>
			<div class="text-[10.5px] text-emerald">{formatPct(m.netTp2Pct, { withSign: true })}</div>
		</div>
		<div class="rounded-lg border border-hairline bg-canvas/50 p-2.5">
			<div class="text-[10.5px] text-ink-muted font-sans">R:R Net / Batas BEI</div>
			<div class="font-semibold text-ink">1:{m.rr1.toFixed(2)} | 1:{m.rr2.toFixed(2)}</div>
			<div class="text-[10.5px] text-ink-secondary">ARB {formatNumber(m.arb, 0)} / ARA {formatNumber(m.ara, 0)}</div>
		</div>
	</div>
</div>
