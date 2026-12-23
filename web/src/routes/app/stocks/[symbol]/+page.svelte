<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import type { StockDetailResponse } from '$lib/types';
	import {
		formatDateID,
		formatLot,
		formatNumber,
		formatPct,
		formatRupiahCompact,
		formatRupiahPrice,
		formatVolume,
		isFiniteNumber
	} from '$lib/format';
	import CandlestickChart from '$lib/components/CandlestickChart.svelte';
	import ForeignFlowChart from '$lib/components/ForeignFlowChart.svelte';
	import StockMetricsPanels from '$lib/components/stock/StockMetricsPanels.svelte';
	import TradePlanCard from '$lib/components/stock/TradePlanCard.svelte';
	import ScoreBadge from '$lib/components/ScoreBadge.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import { computeAtr14, defaultTradeLevels, type TradeLevels } from '$lib/tradePlan';
	import { ArrowLeft, Loader2, RefreshCw, Star } from 'lucide-svelte';

	const symbol = $derived((page.params.symbol ?? '').toUpperCase());

	let days = $state(180);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let detail = $state<StockDetailResponse | null>(null);
	let watchLoading = $state(false);
	let watchError = $state<string | null>(null);
	let showOverlay = $state(true);
	let capitalIdr = $state(3_000_000);
	let customLevels = $state<TradeLevels | null>(null);
	let lastLevelKey = $state('');

	const timeframes = [
		{ label: '60H', value: 60 },
		{ label: '120H', value: 120 },
		{ label: '180H', value: 180 },
		{ label: '260H', value: 260 }
	];

	async function loadDetail(sym: string, tf: number) {
		if (!sym) return;
		loading = true;
		error = null;
		try {
			detail = await api.stockDetail(sym, tf);
		} catch (err) {
			error = err instanceof Error ? err.message : `Gagal memuat detail ${sym}.`;
			detail = null;
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		loadDetail(symbol, days);
	});

	async function toggleWatch() {
		if (!detail) return;
		watchLoading = true;
		watchError = null;
		try {
			if (detail.watched) {
				await api.removeWatchlist(detail.symbol);
				detail.watched = false;
			} else {
				await api.addWatchlist(detail.symbol);
				detail.watched = true;
			}
		} catch (err) {
			watchError = err instanceof ApiError ? err.message : 'Gagal memperbarui watchlist.';
		} finally {
			watchLoading = false;
		}
	}

	const latest = $derived(detail?.latest ?? null);
	const bars = $derived(detail?.bars ?? []);
	const activeModels = $derived(detail?.active_models ?? []);
	const atr14 = $derived(computeAtr14(bars));
	const refPrice = $derived(latest?.close ?? bars[bars.length - 1]?.close ?? 0);
	const activeLevels = $derived(
		customLevels ?? (refPrice > 0 ? defaultTradeLevels(refPrice, atr14) : null)
	);

	$effect(() => {
		const key = `${symbol}:${refPrice}`;
		if (symbol && refPrice > 0 && key !== lastLevelKey) {
			lastLevelKey = key;
			customLevels = defaultTradeLevels(refPrice, atr14);
		}
	});
</script>

<svelte:head>
	<title>{symbol || 'Detail Saham'} - hajarkanan</title>
</svelte:head>

<div class="space-y-5">
	<div class="flex flex-wrap items-center justify-between gap-2">
		<a href="/app" class="inline-flex items-center gap-1.5 text-xs text-ink-secondary hover:text-ink transition-colors">
			<ArrowLeft class="h-3.5 w-3.5" />
			<span>Kembali ke Screener</span>
		</a>
		<button type="button" class="btn-secondary py-1.5 text-xs" onclick={() => loadDetail(symbol, days)} disabled={loading}>
			<RefreshCw class="h-3.5 w-3.5 {loading ? 'animate-spin' : ''}" />
			<span>Segarkan</span>
		</button>
	</div>

	{#if error}
		<EmptyState variant="error" title="Gagal memuat detail {symbol}" description={error} onRetry={() => loadDetail(symbol, days)} />
	{:else if loading && !detail}
		<div class="panel p-12 flex flex-col items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-5 w-5 animate-spin text-emerald" />
			<span>Memuat riwayat harga &amp; skor {symbol}...</span>
		</div>
	{:else if detail}
		<div class="panel p-5">
			<div class="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
				<div class="space-y-2">
					<div class="flex flex-wrap items-center gap-2.5">
						<h1 class="font-mono text-2xl font-bold tracking-tight text-ink sm:text-3xl">{detail.symbol}</h1>
						{#if latest?.in_liquid_universe}
							<span class="rounded-full border border-emerald/35 bg-emerald/12 px-2.5 py-0.5 text-[11px] font-medium text-emerald">Likuid (&gt;= Rp 1 M)</span>
						{:else if latest}
							<span class="rounded-full border border-hairline-strong bg-surface-elevated px-2.5 py-0.5 text-[11px] font-medium text-ink-secondary">Di luar universe likuid</span>
						{/if}
						{#if latest?.is_suspended}
							<span class="rounded-full border border-rose/35 bg-rose/12 px-2.5 py-0.5 text-[11px] font-medium text-rose">Suspensi</span>
						{/if}
						{#if latest?.anomaly_flag}
							<span class="rounded-full border border-amber/35 bg-amber/12 px-2.5 py-0.5 text-[11px] font-medium text-amber">Anomali Terdeteksi</span>
						{/if}
					</div>
					<div class="flex flex-wrap items-baseline gap-3">
						<span class="font-num text-2xl font-bold text-ink">
							{formatRupiahPrice(latest?.close ?? bars[bars.length - 1]?.close ?? null)}
						</span>
						<span
							class="font-num text-sm font-semibold {isFiniteNumber(latest?.change_pct)
								? latest.change_pct > 0
									? 'text-emerald'
									: latest.change_pct < 0
										? 'text-rose'
										: 'text-ink-secondary'
								: 'text-ink-muted'}"
						>
							{formatPct(latest?.change_pct, { withSign: true })}
						</span>
						<span class="text-xs text-ink-muted">per {formatDateID(detail.as_of_date ?? latest?.date ?? null)}</span>
					</div>
				</div>

				<div class="flex flex-wrap items-center gap-3">
					{#if latest?.composite_score !== undefined || latest?.signal}
						<div class="rounded-lg border border-hairline bg-canvas/60 px-3.5 py-2 flex items-center gap-2.5">
							<span class="text-[11px] text-ink-muted uppercase">Komposit</span>
							<ScoreBadge score={latest?.composite_score} signal={latest?.signal} />
						</div>
					{/if}
					<button
						type="button"
						onclick={toggleWatch}
						disabled={watchLoading}
						class="inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors {detail.watched
							? 'border-amber/45 bg-amber/15 text-amber hover:bg-amber/22'
							: 'border-hairline-strong bg-surface-elevated text-ink hover:bg-surface-hover'}"
					>
						{#if watchLoading}<Loader2 class="h-3.5 w-3.5 animate-spin" />{:else}<Star class="h-3.5 w-3.5 {detail.watched ? 'fill-amber' : ''}" />{/if}
						<span>{detail.watched ? 'Di Watchlist' : 'Tambah Watchlist'}</span>
					</button>
				</div>
			</div>
			{#if watchError}<p class="mt-2 text-xs text-rose">{watchError}</p>{/if}
		</div>

		<div class="panel p-4 sm:p-5 space-y-4">
			<div class="flex flex-wrap items-center justify-between gap-3">
				<div>
					<h2 class="text-sm font-semibold text-ink">Grafik Harga OHLCV &amp; Volume</h2>
					<p class="text-[11px] text-ink-muted">Arahkan kursor atau sentuh grafik untuk inspeksi nilai harian.</p>
				</div>
				<div class="inline-flex rounded-lg border border-hairline bg-canvas p-0.5">
					{#each timeframes as tf (tf.value)}
						<button
							type="button"
							onclick={() => (days = tf.value)}
							class="rounded-md px-2.5 py-1 text-xs font-num font-medium transition-colors {days === tf.value
								? 'bg-emerald/18 text-emerald'
								: 'text-ink-secondary hover:text-ink'}"
						>
							{tf.label}
						</button>
					{/each}
				</div>
			</div>
			<CandlestickChart {bars} symbol={detail.symbol} height={380} tradeLevels={showOverlay ? activeLevels : null} />
		</div>

		{#if activeLevels}
			<TradePlanCard
				symbol={detail.symbol}
				levels={activeLevels}
				{atr14}
				{capitalIdr}
				{showOverlay}
				onUpdate={(next) => (customLevels = next)}
				onCapitalChange={(cap) => (capitalIdr = cap)}
				onToggleOverlay={() => (showOverlay = !showOverlay)}
				onReset={() => {
					if (refPrice > 0) customLevels = defaultTradeLevels(refPrice, atr14);
				}}
			/>
		{/if}

		<div class="grid gap-5 lg:grid-cols-12">
			<div class="panel p-4 sm:p-5 space-y-3 lg:col-span-7">
				<div>
					<h2 class="text-sm font-semibold text-ink">Arus Asing Bersih Harian</h2>
					<p class="text-[11px] text-ink-muted">Selisih nilai beli asing dan jual asing berdasarkan Ringkasan Saham IDX.</p>
				</div>
				<ForeignFlowChart {bars} height={210} />
			</div>

			<div class="panel p-4 sm:p-5 lg:col-span-5">
				<h2 class="text-sm font-semibold text-ink mb-3">Statistik Sesi Terakhir</h2>
				{#if latest}
					<dl class="grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
						<div><dt class="text-ink-muted">Buka</dt><dd class="font-num font-medium text-ink">{formatRupiahPrice(latest.open)}</dd></div>
						<div><dt class="text-ink-muted">Tinggi / Rendah</dt><dd class="font-num font-medium text-ink">{formatNumber(latest.high, 0)} / {formatNumber(latest.low, 0)}</dd></div>
						<div><dt class="text-ink-muted">Nilai Transaksi</dt><dd class="font-num font-medium text-ink">{formatRupiahCompact(latest.value_idr)}</dd></div>
						<div><dt class="text-ink-muted">Median 20H</dt><dd class="font-num font-medium text-ink">{formatRupiahCompact(latest.median_value_20d)}</dd></div>
						<div><dt class="text-ink-muted">Volume</dt><dd class="font-num text-ink-secondary">{formatVolume(latest.volume)} lbr</dd></div>
						<div><dt class="text-ink-muted">Volume (Lot)</dt><dd class="font-num text-ink-secondary">{formatLot(latest.volume)}</dd></div>
						<div>
							<dt class="text-ink-muted">Frekuensi</dt>
							<dd class="font-num {latest.frequency_available ? 'text-ink-secondary' : 'text-amber'}">
								{latest.frequency_available && isFiniteNumber(latest.frequency) ? `${formatNumber(latest.frequency, 0)}x` : 'Data IDX belum tersedia'}
							</dd>
						</div>
						<div>
							<dt class="text-ink-muted">Asing Bersih</dt>
							<dd class="font-num font-medium {!latest.foreign_available || !isFiniteNumber(latest.foreign_net) ? 'text-amber' : latest.foreign_net > 0 ? 'text-emerald' : latest.foreign_net < 0 ? 'text-rose' : 'text-ink-secondary'}">
								{latest.foreign_available && isFiniteNumber(latest.foreign_net) ? formatRupiahCompact(latest.foreign_net, true) : 'Data IDX belum tersedia'}
							</dd>
						</div>
						{#if latest.foreign_available}
							<div><dt class="text-ink-muted">Asing Beli</dt><dd class="font-num text-emerald">{formatRupiahCompact(latest.foreign_buy)}</dd></div>
							<div><dt class="text-ink-muted">Asing Jual</dt><dd class="font-num text-rose">{formatRupiahCompact(latest.foreign_sell)}</dd></div>
						{/if}
					</dl>
				{:else}
					<p class="text-xs text-ink-muted">Snapshot sesi terakhir tidak tersedia.</p>
				{/if}
			</div>
		</div>

		<StockMetricsPanels {latest} {activeModels} />
	{/if}
</div>
