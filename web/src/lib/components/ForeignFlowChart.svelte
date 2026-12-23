<script lang="ts">
	import type { StockBar } from '$lib/types';
	import { formatDateID, formatDateShortID, formatRupiahCompact, isFiniteNumber } from '$lib/format';
	import { AlertTriangle } from 'lucide-svelte';
	import { onMount } from 'svelte';

	interface Props {
		bars: StockBar[];
		height?: number;
	}

	let { bars = [], height = 210 }: Props = $props();

	let containerEl = $state<HTMLDivElement | null>(null);
	let width = $state(700);
	let hoverIndex = $state<number | null>(null);

	onMount(() => {
		if (!containerEl) return;
		width = Math.max(280, containerEl.clientWidth);
		const ro = new ResizeObserver((entries) => {
			for (const entry of entries) {
				if (entry.contentRect.width > 0) {
					width = Math.max(280, entry.contentRect.width);
				}
			}
		});
		ro.observe(containerEl);
		return () => ro.disconnect();
	});

	const availableBars = $derived(
		bars.filter((b) => b.foreign_available && isFiniteNumber(b.foreign_net))
	);
	const hasAnyData = $derived(availableBars.length > 0);

	const padLeft = 10;
	const padRight = 78;
	const padTop = 16;
	const padBottom = 24;

	const plotW = $derived(Math.max(100, width - padLeft - padRight));
	const plotH = $derived(Math.max(80, height - padTop - padBottom));
	const zeroY = $derived(padTop + plotH / 2);

	const maxAbs = $derived.by(() => {
		let m = 0;
		for (const b of bars) {
			if (b.foreign_available && isFiniteNumber(b.foreign_net)) {
				const a = Math.abs(b.foreign_net);
				if (a > m) m = a;
			}
		}
		return m > 0 ? m * 1.1 : 1;
	});

	const step = $derived(bars.length > 0 ? plotW / bars.length : plotW);
	const barW = $derived(Math.max(1.5, Math.min(10, step * 0.68)));

	function xCenter(i: number): number {
		return padLeft + step * i + step / 2;
	}

	function barHeight(v: number): number {
		return (Math.abs(v) / maxAbs) * (plotH / 2);
	}

	const xTicks = $derived.by(() => {
		if (bars.length === 0) return [];
		if (bars.length === 1) return [0];
		const target = width < 520 ? 3 : 5;
		const count = Math.min(target, bars.length);
		const set = new Set<number>();
		for (let i = 0; i < count; i++) {
			set.add(Math.round((i * (bars.length - 1)) / (count - 1)));
		}
		return Array.from(set).sort((a, b) => a - b);
	});

	const activeBar = $derived(hoverIndex !== null ? bars[hoverIndex] ?? null : null);

	const flowBars = $derived(
		bars.flatMap((bar, i) => {
			if (!bar.foreign_available || !isFiniteNumber(bar.foreign_net)) return [];
			const h = Math.max(1, barHeight(bar.foreign_net));
			const pos = bar.foreign_net >= 0;
			return [{ index: i, date: bar.date, cx: xCenter(i), h, pos }];
		})
	);

	function handlePointerMove(e: PointerEvent) {
		if (!containerEl || bars.length === 0) return;
		const rect = containerEl.getBoundingClientRect();
		const relX = e.clientX - rect.left - padLeft;
		if (relX < 0 || relX > plotW) {
			hoverIndex = null;
			return;
		}
		hoverIndex = Math.max(0, Math.min(bars.length - 1, Math.floor(relX / step)));
	}
</script>

{#if !hasAnyData}
	<div class="rounded-lg border border-amber/30 bg-amber/8 p-4 flex items-start gap-3">
		<div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-amber/30 bg-amber/12 text-amber">
			<AlertTriangle class="h-4 w-4" />
		</div>
		<div class="min-w-0">
			<div class="flex flex-wrap items-center gap-2">
				<h4 class="text-sm font-semibold text-amber">Data IDX belum tersedia</h4>
				<span class="rounded-full border border-amber/35 bg-amber/12 px-2 py-0.5 text-[10px] font-medium text-amber">
					foreign_available: false
				</span>
			</div>
			<p class="mt-1 text-xs leading-relaxed text-ink-secondary">
				Sumber publik IDX untuk arus beli/jual asing tidak tersedia pada rentang ini (nilai tidak disubstitusi menjadi nol).
				Impor CSV/JSON Ringkasan Saham IDX ke direktori <code class="rounded bg-canvas/80 px-1.5 py-0.5 font-mono text-[11px] text-ink">data/raw/idx_summary_imports/</code>
				lalu jalankan ulang pipeline Python untuk menampilkan grafik arus asing harian.
			</p>
		</div>
	</div>
{:else}
	<div class="w-full">
		<div
			bind:this={containerEl}
			class="relative w-full select-none"
			style="height: {height}px"
			role="img"
			aria-label="Grafik arus asing bersih harian"
			onpointermove={handlePointerMove}
			onpointerleave={() => (hoverIndex = null)}
		>
			<svg {width} {height} class="block overflow-visible">
				<!-- Top/zero/bottom grid -->
				<line x1={padLeft} y1={padTop} x2={width - padRight} y2={padTop} stroke="#1e293b" stroke-dasharray="3 3" />
				<line x1={padLeft} y1={zeroY} x2={width - padRight} y2={zeroY} stroke="#334155" stroke-width="1.2" />
				<line x1={padLeft} y1={padTop + plotH} x2={width - padRight} y2={padTop + plotH} stroke="#1e293b" stroke-dasharray="3 3" />

				<text x={width - padRight + 8} y={padTop + 4} fill="#10b981" font-size="10" font-family="JetBrains Mono, monospace">
					+{formatRupiahCompact(maxAbs / 1.1).replace('Rp ', '')}
				</text>
				<text x={width - padRight + 8} y={zeroY + 3.5} fill="#6f829a" font-size="10" font-family="JetBrains Mono, monospace">
					0
				</text>
				<text x={width - padRight + 8} y={padTop + plotH + 3} fill="#f43f5e" font-size="10" font-family="JetBrains Mono, monospace">
					-{formatRupiahCompact(maxAbs / 1.1).replace('Rp ', '')}
				</text>

				{#each flowBars as fb (fb.date)}
					<rect
						x={fb.cx - barW / 2}
						y={fb.pos ? zeroY - fb.h : zeroY}
						width={barW}
						height={fb.h}
						rx="0.5"
						fill={hoverIndex === fb.index ? (fb.pos ? '#34d399' : '#fb7185') : fb.pos ? 'rgba(16, 185, 129, 0.78)' : 'rgba(244, 63, 94, 0.78)'}
					/>
				{/each}

				{#each xTicks as idx (idx)}
					<text
						x={xCenter(idx)}
						y={height - 6}
						text-anchor={idx === 0 ? 'start' : idx === bars.length - 1 ? 'end' : 'middle'}
						fill="#6f829a"
						font-size="10"
						font-family="JetBrains Mono, monospace"
					>
						{formatDateShortID(bars[idx].date)}
					</text>
				{/each}

				{#if hoverIndex !== null}
					<line
						x1={xCenter(hoverIndex)}
						y1={padTop}
						x2={xCenter(hoverIndex)}
						y2={padTop + plotH}
						stroke="#475569"
						stroke-dasharray="2 2"
					/>
				{/if}
			</svg>

			{#if activeBar}
				<div
					class="pointer-events-none absolute top-1 z-10 rounded-lg border border-hairline-strong bg-surface/95 px-2.5 py-1.5 text-[11px] shadow-lg {hoverIndex !== null && xCenter(hoverIndex) > width * 0.58
						? 'left-2'
						: 'right-[84px]'}"
				>
					<div class="font-semibold text-ink">{formatDateID(activeBar.date)}</div>
					{#if activeBar.foreign_available && isFiniteNumber(activeBar.foreign_net)}
						<div class="font-num mt-0.5 {activeBar.foreign_net >= 0 ? 'text-emerald' : 'text-rose'}">
							Asing Bersih: {formatRupiahCompact(activeBar.foreign_net, true)}
						</div>
					{:else}
						<div class="mt-0.5 text-amber">Data IDX belum tersedia</div>
					{/if}
				</div>
			{/if}
		</div>
		<div class="mt-1 flex items-center justify-between text-[11px] text-ink-muted">
			<span>Cakupan baris dengan data asing: <span class="font-num text-ink-secondary">{availableBars.length}/{bars.length}</span> hari</span>
			<div class="flex items-center gap-3">
				<span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-xs bg-emerald"></span>Beli Bersih</span>
				<span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-xs bg-rose"></span>Jual Bersih</span>
			</div>
		</div>
	</div>
{/if}
