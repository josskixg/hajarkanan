<script lang="ts">
	import type { EquityPoint } from '$lib/types';
	import { formatDateID, formatDateShortID, formatNumber, formatPct, isFiniteNumber } from '$lib/format';
	import { onMount } from 'svelte';

	interface Props {
		points: EquityPoint[];
		strategyLabel?: string;
		benchmarkLabel?: string;
		height?: number;
	}

	let {
		points = [],
		strategyLabel = 'Strategi Model',
		benchmarkLabel = 'Benchmark',
		height = 300
	}: Props = $props();

	let containerEl = $state<HTMLDivElement | null>(null);
	let width = $state(760);
	let hoverIndex = $state<number | null>(null);

	onMount(() => {
		if (!containerEl) return;
		width = Math.max(300, containerEl.clientWidth);
		const ro = new ResizeObserver((entries) => {
			for (const entry of entries) {
				if (entry.contentRect.width > 0) {
					width = Math.max(300, entry.contentRect.width);
				}
			}
		});
		ro.observe(containerEl);
		return () => ro.disconnect();
	});

	const validPoints = $derived(points.filter((p) => isFiniteNumber(p.equity)));
	const hasBenchmark = $derived(validPoints.some((p) => isFiniteNumber(p.benchmark)));

	const padLeft = 10;
	const padRight = 64;
	const padTop = 18;
	const padBottom = 26;

	const plotW = $derived(Math.max(100, width - padLeft - padRight));
	const plotH = $derived(Math.max(100, height - padTop - padBottom));

	const bounds = $derived.by(() => {
		if (validPoints.length === 0) return { min: 0.9, max: 1.1 };
		let min = Infinity;
		let max = -Infinity;
		for (const p of validPoints) {
			if (p.equity < min) min = p.equity;
			if (p.equity > max) max = p.equity;
			if (isFiniteNumber(p.benchmark)) {
				if (p.benchmark < min) min = p.benchmark;
				if (p.benchmark > max) max = p.benchmark;
			}
		}
		if (min === max) return { min: min - 0.05, max: max + 0.05 };
		const span = max - min;
		return { min: min - span * 0.08, max: max + span * 0.08 };
	});

	function xAt(i: number): number {
		if (validPoints.length <= 1) return padLeft + plotW / 2;
		return padLeft + (i / (validPoints.length - 1)) * plotW;
	}

	function yAt(val: number): number {
		const span = bounds.max - bounds.min || 1;
		return padTop + ((bounds.max - val) / span) * plotH;
	}

	const strategyPath = $derived.by(() => {
		if (validPoints.length === 0) return '';
		return validPoints
			.map((p, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(2)},${yAt(p.equity).toFixed(2)}`)
			.join(' ');
	});

	const areaPath = $derived.by(() => {
		if (validPoints.length < 2) return '';
		const lastX = xAt(validPoints.length - 1).toFixed(2);
		const firstX = xAt(0).toFixed(2);
		const bottom = (padTop + plotH).toFixed(2);
		return `${strategyPath} L${lastX},${bottom} L${firstX},${bottom} Z`;
	});

	const benchmarkPath = $derived.by(() => {
		if (!hasBenchmark) return '';
		let d = '';
		let started = false;
		for (let i = 0; i < validPoints.length; i++) {
			const b = validPoints[i].benchmark;
			if (!isFiniteNumber(b)) {
				started = false;
				continue;
			}
			d += `${started ? 'L' : 'M'}${xAt(i).toFixed(2)},${yAt(b).toFixed(2)} `;
			started = true;
		}
		return d.trim();
	});

	const yTickRows = $derived.by(() => {
		const count = 4;
		const out: { tick: number; y: number }[] = [];
		for (let i = 0; i <= count; i++) {
			const tick = bounds.min + ((bounds.max - bounds.min) * i) / count;
			out.push({ tick, y: yAt(tick) });
		}
		return out;
	});

	const xTicks = $derived.by(() => {
		if (validPoints.length === 0) return [];
		if (validPoints.length === 1) return [0];
		const target = width < 520 ? 3 : 5;
		const count = Math.min(target, validPoints.length);
		const set = new Set<number>();
		for (let i = 0; i < count; i++) {
			set.add(Math.round((i * (validPoints.length - 1)) / (count - 1)));
		}
		return Array.from(set).sort((a, b) => a - b);
	});

	const activePoint = $derived(hoverIndex !== null ? validPoints[hoverIndex] ?? null : null);
	const activeX = $derived(hoverIndex !== null ? xAt(hoverIndex) : null);

	function handlePointerMove(e: PointerEvent) {
		if (!containerEl || validPoints.length === 0) return;
		const rect = containerEl.getBoundingClientRect();
		const relX = e.clientX - rect.left - padLeft;
		if (relX < 0 || relX > plotW) {
			hoverIndex = null;
			return;
		}
		if (validPoints.length === 1) {
			hoverIndex = 0;
			return;
		}
		const idx = Math.round((relX / plotW) * (validPoints.length - 1));
		hoverIndex = Math.max(0, Math.min(validPoints.length - 1, idx));
	}
</script>

{#if validPoints.length === 0}
	<div
		class="flex items-center justify-center rounded-lg border border-dashed border-hairline-strong bg-canvas/50 text-xs text-ink-muted"
		style="height: {height}px"
	>
		Kurva ekuitas belum tersedia untuk eksperimen ini.
	</div>
{:else}
	<div class="w-full space-y-2">
		<div class="flex flex-wrap items-center gap-4 text-xs text-ink-secondary">
			<span class="inline-flex items-center gap-1.5">
				<span class="h-0.5 w-4 rounded bg-emerald"></span>
				{strategyLabel}
			</span>
			{#if hasBenchmark}
				<span class="inline-flex items-center gap-1.5">
					<span class="h-0.5 w-4 rounded bg-ink-muted border-t border-dashed border-ink-secondary"></span>
					{benchmarkLabel}
				</span>
			{/if}
			<span class="text-[11px] text-ink-muted ml-auto">Nilai awal diindeks ke 1,00x</span>
		</div>

		<div
			bind:this={containerEl}
			class="relative w-full select-none"
			style="height: {height}px"
			role="img"
			aria-label="Kurva ekuitas uji balik strategi terhadap benchmark"
			onpointermove={handlePointerMove}
			onpointerleave={() => (hoverIndex = null)}
		>
			<svg {width} {height} class="block overflow-visible">
				<defs>
					<linearGradient id="hk-equity-grad" x1="0" y1="0" x2="0" y2="1">
						<stop offset="0%" stop-color="#10b981" stop-opacity="0.24" />
						<stop offset="100%" stop-color="#10b981" stop-opacity="0.01" />
					</linearGradient>
				</defs>

				{#each yTickRows as row (row.tick)}
					<line x1={padLeft} y1={row.y} x2={width - padRight} y2={row.y} stroke="#1e293b" stroke-dasharray="3 3" />
					<text x={width - padRight + 8} y={row.y + 3.5} fill="#6f829a" font-size="10.5" font-family="JetBrains Mono, monospace">
						{formatNumber(row.tick, 2)}x
					</text>
				{/each}

				<!-- Baseline 1.00x -->
				{#if bounds.min <= 1 && bounds.max >= 1}
					<line
						x1={padLeft}
						y1={yAt(1)}
						x2={width - padRight}
						y2={yAt(1)}
						stroke="#334155"
						stroke-width="1"
					/>
				{/if}

				{#if areaPath}
					<path d={areaPath} fill="url(#hk-equity-grad)" />
				{/if}

				{#if benchmarkPath}
					<path
						d={benchmarkPath}
						fill="none"
						stroke="#6f829a"
						stroke-width="1.6"
						stroke-dasharray="5 4"
					/>
				{/if}

				<path d={strategyPath} fill="none" stroke="#10b981" stroke-width="2.1" stroke-linejoin="round" />

				{#each xTicks as idx (idx)}
					<text
						x={xAt(idx)}
						y={height - 6}
						text-anchor={idx === 0 ? 'start' : idx === validPoints.length - 1 ? 'end' : 'middle'}
						fill="#6f829a"
						font-size="10"
						font-family="JetBrains Mono, monospace"
					>
						{formatDateShortID(validPoints[idx].date)}
					</text>
				{/each}

				{#if activeX !== null && activePoint}
					<line x1={activeX} y1={padTop} x2={activeX} y2={padTop + plotH} stroke="#475569" stroke-dasharray="3 3" />
					{#if isFiniteNumber(activePoint.benchmark)}
						<circle cx={activeX} cy={yAt(activePoint.benchmark)} r="3.2" fill="#9fb0c4" stroke="#0b0f14" stroke-width="1.5" />
					{/if}
					<circle cx={activeX} cy={yAt(activePoint.equity)} r="4" fill="#10b981" stroke="#0b0f14" stroke-width="1.5" />
				{/if}
			</svg>

			{#if activePoint}
				<div
					class="pointer-events-none absolute top-2 z-10 w-48 rounded-lg border border-hairline-strong bg-surface/95 p-2.5 text-[11px] shadow-xl {hoverIndex !== null && xAt(hoverIndex) > width * 0.56
						? 'left-3'
						: 'right-[72px]'}"
				>
					<div class="mb-1 border-b border-hairline pb-1 font-semibold text-ink">
						{formatDateID(activePoint.date)}
					</div>
					<div class="grid grid-cols-2 gap-y-0.5 font-num">
						<span class="text-ink-muted">Strategi</span>
						<span class="text-right font-semibold text-emerald">
							{formatNumber(activePoint.equity, 3)}x
							<span class="ml-1 text-[10px]">
								({formatPct(activePoint.equity - 1, { isRatio: true, withSign: true, decimals: 1 })})
							</span>
						</span>
						{#if isFiniteNumber(activePoint.benchmark)}
							<span class="text-ink-muted">Benchmark</span>
							<span class="text-right text-ink-secondary">
								{formatNumber(activePoint.benchmark, 3)}x
								<span class="ml-1 text-[10px]">
									({formatPct(activePoint.benchmark - 1, { isRatio: true, withSign: true, decimals: 1 })})
								</span>
							</span>
						{/if}
					</div>
				</div>
			{/if}
		</div>
	</div>
{/if}
