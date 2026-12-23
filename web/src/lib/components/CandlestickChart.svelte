<script lang="ts">
	import type { StockBar } from '$lib/types';
	import {
		formatDateID,
		formatDateShortID,
		formatLot,
		formatNumber,
		formatPct,
		formatRupiahCompact,
		formatRupiahPrice,
		formatVolume
	} from '$lib/format';
	import type { TradeLevels } from '$lib/tradePlan';
	import TradePlanOverlay from '$lib/components/chart/TradePlanOverlay.svelte';
	import { onMount } from 'svelte';

	interface Props {
		bars: StockBar[];
		symbol?: string;
		height?: number;
		tradeLevels?: TradeLevels | null;
	}

	let { bars = [], symbol = '', height = 380, tradeLevels = null }: Props = $props();

	let containerEl = $state<HTMLDivElement | null>(null);
	let width = $state(800);
	let hoverIndex = $state<number | null>(null);

	onMount(() => {
		if (!containerEl) return;
		width = Math.max(320, containerEl.clientWidth);
		const ro = new ResizeObserver((entries) => {
			for (const entry of entries) {
				if (entry.contentRect.width > 0) width = Math.max(320, entry.contentRect.width);
			}
		});
		ro.observe(containerEl);
		return () => ro.disconnect();
	});

	const padLeft = 10;
	const padRight = 82;
	const padTop = 18;
	const padBottom = 26;
	const volGap = 14;

	const validBars = $derived(
		bars.filter((b) => [b.open, b.high, b.low, b.close].every(Number.isFinite))
	);
	const plotW = $derived(Math.max(100, width - padLeft - padRight));
	const innerH = $derived(Math.max(120, height - padTop - padBottom));
	const priceH = $derived(Math.round(innerH * 0.74));
	const volTop = $derived(padTop + priceH + volGap);
	const volH = $derived(Math.max(32, innerH - priceH - volGap));

	const priceBounds = $derived.by(() => {
		if (validBars.length === 0) return { min: 0, max: 100 };
		let min = Infinity, max = -Infinity;
		for (const b of validBars) {
			if (b.low < min) min = b.low;
			if (b.high > max) max = b.high;
		}
		if (tradeLevels) {
			for (const p of [tradeLevels.sl, tradeLevels.entry, tradeLevels.bep, tradeLevels.tp1, tradeLevels.tp2]) {
				if (Number.isFinite(p) && p > 0) {
					if (p < min) min = p;
					if (p > max) max = p;
				}
			}
		}
		if (!Number.isFinite(min) || !Number.isFinite(max)) return { min: 0, max: 100 };
		if (min === max) {
			const pad = Math.max(1, min * 0.03);
			return { min: min - pad, max: max + pad };
		}
		const span = max - min;
		return { min: Math.max(0, min - span * 0.06), max: max + span * 0.06 };
	});

	const maxVol = $derived.by(() => {
		let m = 0;
		for (const b of validBars) {
			if (Number.isFinite(b.volume) && b.volume > m) m = b.volume;
		}
		return m > 0 ? m : 1;
	});

	const step = $derived(validBars.length > 0 ? plotW / validBars.length : plotW);
	const bodyW = $derived(Math.max(1.5, Math.min(11, step * 0.66)));

	function xCenter(i: number): number {
		return padLeft + step * i + step / 2;
	}

	function yPrice(p: number): number {
		const { min, max } = priceBounds;
		const span = max - min || 1;
		return padTop + ((max - p) / span) * priceH;
	}

	function yVol(v: number): number {
		return volTop + volH - (Math.max(0, v) / maxVol) * volH;
	}

	const priceTickRows = $derived.by(() => {
		const { min, max } = priceBounds;
		const count = 4;
		const out: { tick: number; y: number }[] = [];
		for (let i = 0; i <= count; i++) {
			const tick = min + ((max - min) * i) / count;
			out.push({ tick, y: yPrice(tick) });
		}
		return out;
	});

	const xTickRows = $derived.by(() => {
		if (validBars.length === 0) return [];
		if (validBars.length === 1) return [{ idx: 0, cx: xCenter(0) }];
		const target = width < 520 ? 3 : 5;
		const count = Math.min(target, validBars.length);
		const set = new Set<number>();
		for (let i = 0; i < count; i++) {
			set.add(Math.round((i * (validBars.length - 1)) / (count - 1)));
		}
		return Array.from(set)
			.sort((a, b) => a - b)
			.map((idx) => ({ idx, cx: xCenter(idx) }));
	});

	const chartBars = $derived(
		validBars.map((bar, i) => {
			const cx = xCenter(i);
			const up = bar.close >= bar.open;
			const vy = yVol(bar.volume);
			const vh = Math.max(1, volTop + volH - vy);
			const color = bar.is_suspended ? '#6f829a' : up ? '#10b981' : '#f43f5e';
			const yHigh = yPrice(bar.high);
			const yLow = yPrice(bar.low);
			const yOpen = yPrice(bar.open);
			const yClose = yPrice(bar.close);
			return {
				date: bar.date,
				cx,
				up,
				vy,
				vh,
				color,
				yHigh,
				yLow,
				rectY: Math.min(yOpen, yClose),
				rectH: Math.max(1.2, Math.abs(yClose - yOpen))
			};
		})
	);

	const activeBar = $derived(hoverIndex !== null ? validBars[hoverIndex] ?? null : null);
	const activeCrosshair = $derived(
		hoverIndex !== null && activeBar
			? { cx: xCenter(hoverIndex), cy: yPrice(activeBar.close) }
			: null
	);
	const activePrevClose = $derived(
		hoverIndex !== null && hoverIndex > 0 ? validBars[hoverIndex - 1]?.close ?? null : null
	);
	const activeChangePct = $derived.by(() => {
		if (!activeBar || !activePrevClose || activePrevClose <= 0) return null;
		return ((activeBar.close - activePrevClose) / activePrevClose) * 100;
	});

	const tooltipAlignRight = $derived(hoverIndex !== null && xCenter(hoverIndex) > width * 0.56);

	function handlePointerMove(e: PointerEvent) {
		if (!containerEl || validBars.length === 0) return;
		const rect = containerEl.getBoundingClientRect();
		const relX = e.clientX - rect.left - padLeft;
		if (relX < 0 || relX > plotW) {
			hoverIndex = null;
			return;
		}
		const idx = Math.floor(relX / step);
		hoverIndex = Math.max(0, Math.min(validBars.length - 1, idx));
	}

	function handlePointerLeave() {
		hoverIndex = null;
	}
</script>

<div class="w-full">
	{#if validBars.length === 0}
		<div
			class="flex items-center justify-center rounded-lg border border-dashed border-hairline-strong bg-canvas/50 text-xs text-ink-muted"
			style="height: {height}px"
		>
			Data OHLCV belum tersedia untuk grafik {symbol || 'saham ini'}.
		</div>
	{:else}
		<div
			bind:this={containerEl}
			class="relative w-full select-none touch-pan-y"
			style="height: {height}px"
			role="img"
			aria-label="Grafik candlestick dan volume {symbol}"
			onpointermove={handlePointerMove}
			onpointerleave={handlePointerLeave}
		>
			<svg {width} {height} class="block overflow-visible">
				<!-- Horizontal price grid & labels -->
				{#each priceTickRows as row (row.tick)}
					<line
						x1={padLeft}
						y1={row.y}
						x2={width - padRight}
						y2={row.y}
						stroke="#1e293b"
						stroke-dasharray="3 3"
						stroke-width="1"
					/>
					<text
						x={width - padRight + 8}
						y={row.y + 3.5}
						fill="#6f829a"
						font-size="10.5"
						font-family="JetBrains Mono, monospace"
					>
						{formatNumber(row.tick, 0)}
					</text>
				{/each}

				<!-- Volume divider line -->
				<line
					x1={padLeft}
					y1={volTop - volGap / 2}
					x2={width - padRight}
					y2={volTop - volGap / 2}
					stroke="#1e293b"
					stroke-width="1"
				/>
				<text
					x={width - padRight + 8}
					y={volTop + 10}
					fill="#6f829a"
					font-size="10"
					font-family="JetBrains Mono, monospace"
				>
					Vol: {formatVolume(maxVol)}
				</text>

				<!-- Volume bars -->
				{#each chartBars as b (b.date)}
					<rect
						x={b.cx - bodyW / 2}
						y={b.vy}
						width={bodyW}
						height={b.vh}
						fill={b.up ? 'rgba(16, 185, 129, 0.32)' : 'rgba(244, 63, 94, 0.32)'}
						rx="0.5"
					/>
				{/each}

				<!-- Candlesticks -->
				{#each chartBars as b (b.date)}
					<line x1={b.cx} y1={b.yHigh} x2={b.cx} y2={b.yLow} stroke={b.color} stroke-width="1.2" />
					<rect x={b.cx - bodyW / 2} y={b.rectY} width={bodyW} height={b.rectH} fill={b.color} rx="0.5" />
				{/each}
				{#if tradeLevels}
					<TradePlanOverlay levels={tradeLevels} {padLeft} {padRight} {width} {yPrice} />
				{/if}

				<!-- X axis date labels -->
				{#each xTickRows as t (t.idx)}
					<text
						x={t.cx}
						y={height - 7}
						text-anchor={t.idx === 0 ? 'start' : t.idx === validBars.length - 1 ? 'end' : 'middle'}
						fill="#6f829a"
						font-size="10.5"
						font-family="JetBrains Mono, monospace"
					>
						{formatDateShortID(validBars[t.idx].date)}
					</text>
				{/each}

				<!-- Hover Crosshair -->
				{#if activeCrosshair && activeBar}
					<line
						x1={activeCrosshair.cx}
						y1={padTop}
						x2={activeCrosshair.cx}
						y2={volTop + volH}
						stroke="#475569"
						stroke-dasharray="3 3"
						stroke-width="1"
					/>
					<line
						x1={padLeft}
						y1={activeCrosshair.cy}
						x2={width - padRight}
						y2={activeCrosshair.cy}
						stroke="#475569"
						stroke-dasharray="3 3"
						stroke-width="1"
					/>
					<circle
						cx={activeCrosshair.cx}
						cy={activeCrosshair.cy}
						r="3.5"
						fill={activeBar.close >= activeBar.open ? '#10b981' : '#f43f5e'}
						stroke="#0b0f14"
						stroke-width="1.5"
					/>
					<rect
						x={width - padRight + 2}
						y={activeCrosshair.cy - 9}
						width={padRight - 4}
						height="18"
						rx="3"
						fill="#1e293b"
						stroke="#334155"
					/>
					<text
						x={width - padRight + 8}
						y={activeCrosshair.cy + 3.5}
						fill="#e8eef5"
						font-size="10"
						font-weight="600"
						font-family="JetBrains Mono, monospace"
					>
						{formatNumber(activeBar.close, 0)}
					</text>
				{/if}
			</svg>

			<!-- Floating OHLCV tooltip -->
			{#if activeBar}
				<div
					class="pointer-events-none absolute top-2 z-10 w-52 rounded-lg border border-hairline-strong bg-surface/95 p-2.5 text-[11px] shadow-xl backdrop-blur-sm {tooltipAlignRight
						? 'left-3'
						: 'right-[76px]'}"
				>
					<div class="mb-1.5 flex items-center justify-between border-b border-hairline pb-1">
						<span class="font-semibold text-ink">{formatDateID(activeBar.date)}</span>
						{#if activeChangePct !== null}
							<span
								class="font-num font-semibold {activeChangePct > 0
									? 'text-emerald'
									: activeChangePct < 0
										? 'text-rose'
										: 'text-ink-secondary'}"
							>
								{formatPct(activeChangePct, { withSign: true })}
							</span>
						{/if}
					</div>
					<div class="grid grid-cols-2 gap-x-3 gap-y-0.5 font-num">
						<span class="text-ink-muted">Buka</span>
						<span class="text-right text-ink">{formatRupiahPrice(activeBar.open)}</span>
						<span class="text-ink-muted">Tinggi</span>
						<span class="text-right text-ink">{formatRupiahPrice(activeBar.high)}</span>
						<span class="text-ink-muted">Rendah</span>
						<span class="text-right text-ink">{formatRupiahPrice(activeBar.low)}</span>
						<span class="text-ink-muted">Tutup</span>
						<span
							class="text-right font-semibold {activeBar.close >= activeBar.open
								? 'text-emerald'
								: 'text-rose'}"
						>
							{formatRupiahPrice(activeBar.close)}
						</span>
						<span class="text-ink-muted">Volume</span>
						<span class="text-right text-ink-secondary">{formatLot(activeBar.volume)}</span>
						<span class="text-ink-muted">Nilai</span>
						<span class="text-right text-ink-secondary">{formatRupiahCompact(activeBar.value_idr)}</span>
						{#if activeBar.foreign_available && activeBar.foreign_net !== null && activeBar.foreign_net !== undefined}
							<span class="text-ink-muted">Asing Bersih</span>
							<span
								class="text-right font-medium {activeBar.foreign_net > 0
									? 'text-emerald'
									: activeBar.foreign_net < 0
										? 'text-rose'
										: 'text-ink-secondary'}"
							>
								{formatRupiahCompact(activeBar.foreign_net, true)}
							</span>
						{/if}
					</div>
				</div>
			{/if}
		</div>
	{/if}
</div>
