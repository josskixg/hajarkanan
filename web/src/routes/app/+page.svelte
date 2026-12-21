<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api';
	import type { ActiveModel, ScreenerResponse, StockRow } from '$lib/types';
	import { formatDateID, formatNumber } from '$lib/format';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import ScreenerFilters from '$lib/components/screener/ScreenerFilters.svelte';
	import ScreenerTable from '$lib/components/screener/ScreenerTable.svelte';
	import { AlertTriangle, Calendar, Loader2, RefreshCw } from 'lucide-svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let data = $state<ScreenerResponse | null>(null);

	let searchQuery = $state('');
	let selectedDate = $state('');
	let onlyLiquid = $state(true);
	let onlyWatched = $state(false);
	let minValue = $state<number>(0);
	let sortBy = $state('composite_score');
	let sortDir = $state<'asc' | 'desc'>('desc');
	let limit = $state(50);
	let offset = $state(0);

	let togglingSymbol = $state<string | null>(null);
	let toastMsg = $state<{ text: string; tone: 'ok' | 'err' } | null>(null);
	let searchDebounce: number | undefined;

	function showToast(text: string, tone: 'ok' | 'err' = 'ok') {
		toastMsg = { text, tone };
		window.setTimeout(() => {
			if (toastMsg?.text === text) toastMsg = null;
		}, 3200);
	}

	async function loadScreener(resetOffset = false) {
		if (resetOffset) offset = 0;
		loading = true;
		error = null;
		try {
			const res = await api.screener({
				q: searchQuery.trim() || undefined,
				min_value: minValue > 0 ? minValue : undefined,
				sort: sortBy,
				dir: sortDir,
				limit,
				offset,
				only_liquid: onlyLiquid,
				only_watched: onlyWatched,
				date: selectedDate || undefined
			});
			data = res;
			if (!selectedDate && res.as_of_date) {
				selectedDate = res.as_of_date;
			}
		} catch (err) {
			error = err instanceof Error ? err.message : 'Gagal memuat data screener.';
			data = null;
		} finally {
			loading = false;
		}
	}

	function handleSearchInput(val: string) {
		searchQuery = val;
		window.clearTimeout(searchDebounce);
		searchDebounce = window.setTimeout(() => loadScreener(true), 300);
	}

	function toggleSort(column: string) {
		if (sortBy === column) {
			sortDir = sortDir === 'desc' ? 'asc' : 'desc';
		} else {
			sortBy = column;
			sortDir = column === 'symbol' ? 'asc' : 'desc';
		}
		loadScreener(true);
	}

	async function toggleWatch(row: StockRow) {
		togglingSymbol = row.symbol;
		try {
			if (row.watched) {
				await api.removeWatchlist(row.symbol);
				row.watched = false;
				showToast(`${row.symbol} dihapus dari watchlist.`);
				if (onlyWatched) await loadScreener(false);
			} else {
				await api.addWatchlist(row.symbol);
				row.watched = true;
				showToast(`${row.symbol} ditambahkan ke watchlist.`);
			}
		} catch (err) {
			showToast(
				err instanceof ApiError ? err.message : `Gagal memperbarui watchlist ${row.symbol}.`,
				'err'
			);
		} finally {
			togglingSymbol = null;
		}
	}

	const items = $derived(data?.items ?? []);
	const total = $derived(data?.total ?? 0);
	const availableDates = $derived(data?.available_dates ?? []);
	const activeModels = $derived<ActiveModel[]>(data?.active_models ?? []);

	const foreignCoverage = $derived.by(() => {
		let count = 0;
		for (const r of items) if (r.foreign_available) count++;
		return { available: count, total: items.length };
	});
	const anomalyCount = $derived(items.filter((r) => r.anomaly_flag).length);
	const watchedCount = $derived(items.filter((r) => r.watched).length);

	onMount(() => {
		loadScreener(true);
		return () => window.clearTimeout(searchDebounce);
	});
</script>

<svelte:head>
	<title>Screener Harian — hajarkanan</title>
</svelte:head>

<div class="space-y-5">
	<div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
		<div>
			<h1 class="text-2xl font-bold tracking-tight text-ink">Screener Harian &amp; Skor ML</h1>
			<p class="mt-1 text-xs text-ink-secondary">
				Pemeringkatan saham BEI berdasarkan snapshot fitur point-in-time dan inferensi ONNX aktif.
			</p>
		</div>
		<div class="flex flex-wrap items-center gap-2">
			{#if availableDates.length > 0}
				<div class="relative flex items-center">
					<Calendar class="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-ink-muted" />
					<select
						aria-label="Pilih tanggal data"
						class="input-field py-1.5 pl-8 pr-7 text-xs font-num w-auto"
						bind:value={selectedDate}
						onchange={() => loadScreener(true)}
					>
						{#each availableDates as d (d)}
							<option value={d}>{formatDateID(d)}</option>
						{/each}
					</select>
				</div>
			{/if}
			<button type="button" class="btn-secondary py-1.5 text-xs" onclick={() => loadScreener(false)} disabled={loading}>
				<RefreshCw class="h-3.5 w-3.5 {loading ? 'animate-spin' : ''}" />
				<span>Segarkan</span>
			</button>
		</div>
	</div>

	<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
		<div class="panel p-4">
			<div class="text-[11px] text-ink-muted uppercase tracking-wide">Tanggal Snapshot</div>
			<div class="mt-1 font-num text-lg font-bold text-ink">
				{formatDateID(data?.as_of_date ?? (selectedDate || null))}
			</div>
			<div class="mt-0.5 text-[11px] text-ink-muted">EOD Bursa Efek Indonesia</div>
		</div>
		<div class="panel p-4">
			<div class="text-[11px] text-ink-muted uppercase tracking-wide">Hasil Filter</div>
			<div class="mt-1 font-num text-lg font-bold text-emerald">
				{formatNumber(total, 0)}
				<span class="text-xs font-normal text-ink-muted">emiten</span>
			</div>
			<div class="mt-0.5 text-[11px] text-ink-muted">
				{onlyLiquid ? 'Likuiditas ≥ Rp 1 M / hari' : 'Termasuk saham tidak likuid'}
			</div>
		</div>
		<div class="panel p-4">
			<div class="text-[11px] text-ink-muted uppercase tracking-wide">Model ONNX Aktif</div>
			<div class="mt-1 font-num text-lg font-bold text-ink">{formatNumber(activeModels.length, 0)}</div>
			<div class="mt-0.5 text-[11px] text-ink-muted truncate">
				{activeModels.length > 0 ? activeModels.map((m) => m.algorithm).join(', ') : 'Belum ada model aktif'}
			</div>
		</div>
		<div class="panel p-4">
			<div class="text-[11px] text-ink-muted uppercase tracking-wide">Data Asing &amp; Anomali</div>
			<div class="mt-1 flex items-baseline gap-2">
				<span class="font-num text-lg font-bold {foreignCoverage.total > 0 && foreignCoverage.available === 0 ? 'text-amber' : 'text-ink'}">
					{foreignCoverage.total > 0 ? `${foreignCoverage.available}/${foreignCoverage.total}` : '—'}
				</span>
				<span class="text-[11px] text-ink-muted">asing</span>
				<span class="text-hairline-strong">·</span>
				<span class="font-num text-sm font-semibold {anomalyCount > 0 ? 'text-amber' : 'text-ink-secondary'}">
					{anomalyCount}
				</span>
				<span class="text-[11px] text-ink-muted">anomali</span>
			</div>
			<div class="mt-0.5 text-[11px] text-ink-muted">{watchedCount} di halaman ini dipantau</div>
		</div>
	</div>

	{#if !loading && items.length > 0 && foreignCoverage.available === 0}
		<div class="flex items-start gap-2.5 rounded-lg border border-amber/30 bg-amber/8 px-3.5 py-2.5 text-xs text-amber/95">
			<AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-amber" />
			<span>
				Kolom <strong>Asing Bersih</strong> saat ini belum tersedia dari sumber publik IDX (ditampilkan sebagai
				<span class="rounded border border-amber/30 bg-amber/12 px-1.5 py-0.5 text-[10px]">Data IDX belum tersedia</span>, bukan nol).
			</span>
		</div>
	{/if}

	<ScreenerFilters
		{searchQuery}
		{onlyLiquid}
		{onlyWatched}
		{minValue}
		{limit}
		onSearchInput={handleSearchInput}
		onToggleLiquid={() => { onlyLiquid = !onlyLiquid; loadScreener(true); }}
		onToggleWatched={() => { onlyWatched = !onlyWatched; loadScreener(true); }}
		onMinValueChange={(v) => { minValue = v; loadScreener(true); }}
		onLimitChange={(v) => { limit = v; loadScreener(true); }}
	/>

	{#if error}
		<EmptyState variant="error" title="Gagal memuat screener harian" description={error} onRetry={() => loadScreener(false)} />
	{:else if loading && !data}
		<div class="panel p-8 flex flex-col items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-5 w-5 animate-spin text-emerald" />
			<span>Memuat snapshot screener…</span>
		</div>
	{:else if items.length === 0}
		<EmptyState
			title="Tidak ada emiten yang cocok dengan filter"
			description="Coba longgarkan filter likuiditas, nilai transaksi minimum, atau kata kunci pencarian. Jika dataset belum terisi, periksa halaman Status Sistem."
		>
			{#snippet actions()}
				<button
					type="button"
					class="btn-secondary"
					onclick={() => {
						searchQuery = '';
						onlyLiquid = false;
						onlyWatched = false;
						minValue = 0;
						loadScreener(true);
					}}
				>
					Reset Filter
				</button>
				<a href="/app/status" class="btn-primary">Cek Status Sistem</a>
			{/snippet}
		</EmptyState>
	{:else}
		<ScreenerTable
			{items}
			{activeModels}
			{total}
			{limit}
			{offset}
			{sortBy}
			{sortDir}
			{loading}
			{togglingSymbol}
			onSort={toggleSort}
			onToggleWatch={toggleWatch}
			onPageChange={(nextOffset) => { offset = nextOffset; loadScreener(false); }}
		/>
	{/if}
</div>

{#if toastMsg}
	<div
		class="fixed bottom-5 right-5 z-50 rounded-lg border px-4 py-2.5 text-xs font-medium shadow-2xl {toastMsg.tone === 'err'
			? 'border-rose/40 bg-surface text-rose'
			: 'border-emerald/40 bg-surface text-emerald'}"
		role="status"
	>
		{toastMsg.text}
	</div>
{/if}
