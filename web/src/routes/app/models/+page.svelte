<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from '$lib/api';
	import type { LeaderboardResponse, ModelExperiment } from '$lib/types';
	import {
		formatDateID,
		formatDateTimeWIB,
		formatNumber,
		formatPct,
		isFiniteNumber,
		labelCvMethod,
		labelTaskType
	} from '$lib/format';
	import EquityCurveChart from '$lib/components/EquityCurveChart.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import { CheckCircle2, Cpu, Info, Loader2, RefreshCw, ShieldCheck } from 'lucide-svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let data = $state<LeaderboardResponse | null>(null);
	let selectedId = $state<string | null>(null);

	async function loadLeaderboard() {
		loading = true;
		error = null;
		try {
			const res = await api.leaderboard();
			data = res;
			const exps = res.experiments ?? [];
			if (!selectedId || !exps.some((e) => e.id === selectedId)) {
				const active = exps.find((e) => e.is_active);
				selectedId = active?.id ?? exps[0]?.id ?? null;
			}
		} catch (err) {
			error = err instanceof Error ? err.message : 'Gagal memuat leaderboard model.';
			data = null;
		} finally {
			loading = false;
		}
	}

	onMount(loadLeaderboard);

	const experiments = $derived(data?.experiments ?? []);
	const assumptions = $derived(data?.backtest_assumptions ?? null);
	const selectedExp = $derived<ModelExperiment | null>(
		experiments.find((e) => e.id === selectedId) ?? experiments[0] ?? null
	);
</script>

<svelte:head>
	<title>Model &amp; Uji Balik — hajarkanan</title>
</svelte:head>

<div class="space-y-5">
	<div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
		<div>
			<h1 class="text-2xl font-bold tracking-tight text-ink">Leaderboard Eksperimen &amp; Uji Balik Model</h1>
			<p class="mt-1 text-xs text-ink-secondary">
				Evaluasi multi-target Python → ONNX menggunakan asumsi eksekusi realistis Bursa Efek Indonesia.
			</p>
		</div>
		<div class="flex items-center gap-2">
			{#if data?.updated_at}
				<span class="font-num text-[11px] text-ink-muted">
					Diperbarui {formatDateTimeWIB(data.updated_at)}
				</span>
			{/if}
			<button type="button" class="btn-secondary py-1.5 text-xs" onclick={loadLeaderboard} disabled={loading}>
				<RefreshCw class="h-3.5 w-3.5 {loading ? 'animate-spin' : ''}" />
				<span>Segarkan</span>
			</button>
		</div>
	</div>

	<!-- BEI Backtest Assumptions Panel -->
	<div class="panel p-4">
		<div class="mb-3 flex items-center gap-2">
			<ShieldCheck class="h-4 w-4 text-emerald" />
			<h2 class="text-xs font-semibold text-ink uppercase tracking-wide">Asumsi Uji Balik BEI</h2>
		</div>
		<div class="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3 lg:grid-cols-6">
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Fee Beli</div>
				<div class="mt-0.5 font-num font-semibold text-ink">
					{assumptions ? formatPct(assumptions.buy_fee, { isRatio: true, decimals: 2 }) : '0,15%'}
				</div>
			</div>
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Fee Jual</div>
				<div class="mt-0.5 font-num font-semibold text-ink">
					{assumptions ? formatPct(assumptions.sell_fee, { isRatio: true, decimals: 2 }) : '0,25%'}
				</div>
			</div>
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Ukuran Lot</div>
				<div class="mt-0.5 font-num font-semibold text-ink">
					{assumptions ? `${formatNumber(assumptions.lot_size, 0)} lembar` : '100 lembar'}
				</div>
			</div>
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Fraksi Harga</div>
				<div class="mt-0.5 font-medium text-ink truncate" title={assumptions?.tick_size_rules ?? 'IDX 5-tier'}>
					{assumptions?.tick_size_rules || 'Fraksi IDX 5-tingkat'}
				</div>
			</div>
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Filter ARA / ARB</div>
				<div class="mt-0.5 font-medium {assumptions ? (assumptions.ara_arb_filtered ? 'text-emerald' : 'text-amber') : 'text-ink-secondary'}">
					{assumptions ? (assumptions.ara_arb_filtered ? 'Aktif' : 'Nonaktif') : 'Disaring'}
				</div>
			</div>
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
				<div class="text-[10px] text-ink-muted">Validasi Silang</div>
				<div class="mt-0.5 font-medium text-ink truncate">
					{assumptions ? labelCvMethod(assumptions.cv_method) : 'Purged Walk-Forward CV'}
				</div>
			</div>
		</div>
	</div>

	{#if error}
		<EmptyState
			variant="error"
			title="Gagal memuat leaderboard model"
			description={error}
			onRetry={loadLeaderboard}
		/>
	{:else if loading && !data}
		<div class="panel p-12 flex flex-col items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-5 w-5 animate-spin text-emerald" />
			<span>Memuat hasil eksperimen…</span>
		</div>
	{:else if experiments.length === 0}
		<EmptyState
			title="Belum ada eksperimen model yang tercatat"
			description="Jalankan pelatihan model Python untuk menghasilkan data/export/model_leaderboard.json dan artefak ONNX."
		/>
	{:else}
		<!-- Leaderboard Table -->
		<div class="panel overflow-hidden">
			<div class="flex items-center justify-between border-b border-hairline px-4 py-3">
				<div class="flex items-center gap-2">
					<Cpu class="h-4 w-4 text-emerald" />
					<span class="text-xs font-semibold text-ink uppercase tracking-wide">
						Peringkat Eksperimen ({experiments.length})
					</span>
				</div>
				<span class="text-[11px] text-ink-muted">Klik baris untuk inspeksi kurva ekuitas &amp; fold CV</span>
			</div>

			<div class="overflow-x-auto">
				<table class="w-full text-left text-xs border-collapse">
					<thead class="border-b border-hairline bg-surface-elevated/70 text-[10.5px] text-ink-muted uppercase tracking-wide">
						<tr>
							<th class="px-3.5 py-2.5 font-medium">Model / Target</th>
							<th class="px-3 py-2.5 font-medium">Algoritma</th>
							<th class="px-3 py-2.5 text-right font-medium">AUC / IC / RMSE</th>
							<th class="px-3 py-2.5 text-right font-medium">Return</th>
							<th class="px-3 py-2.5 text-right font-medium">CAGR</th>
							<th class="px-3 py-2.5 text-right font-medium">Sharpe</th>
							<th class="px-3 py-2.5 text-right font-medium">Max DD</th>
							<th class="px-3 py-2.5 text-right font-medium">Win Rate</th>
							<th class="px-3 py-2.5 text-right font-medium">PF</th>
							<th class="px-3 py-2.5 text-right font-medium">Transaksi</th>
						</tr>
					</thead>
					<tbody class="divide-y divide-hairline">
						{#each experiments as exp (exp.id)}
							{@const selected = selectedExp?.id === exp.id}
							<tr
								onclick={() => (selectedId = exp.id)}
								class="cursor-pointer transition-colors {selected
									? 'bg-emerald/10 hover:bg-emerald/12'
									: 'hover:bg-surface-hover/70'}"
							>
								<td class="px-3.5 py-3">
									<div class="flex flex-wrap items-center gap-1.5">
										<span class="font-semibold text-ink">{exp.name}</span>
										{#if exp.is_active}
											<span class="inline-flex items-center gap-1 rounded-full border border-emerald/40 bg-emerald/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-emerald">
												<CheckCircle2 class="h-2.5 w-2.5" />
												Aktif
											</span>
										{/if}
									</div>
									<div class="mt-0.5 text-[10.5px] text-ink-muted font-mono">
										{exp.target} · {labelTaskType(exp.task_type)}
									</div>
								</td>
								<td class="px-3 py-3 text-ink-secondary whitespace-nowrap">
									{exp.algorithm}
								</td>
								<td class="px-3 py-3 text-right font-num text-ink-secondary whitespace-nowrap">
									{#if isFiniteNumber(exp.metrics?.auc)}
										<span title="AUC">AUC {formatNumber(exp.metrics.auc, 3)}</span>
									{:else if isFiniteNumber(exp.metrics?.ic)}
										<span title="Information Coefficient">IC {formatNumber(exp.metrics.ic, 3)}</span>
									{:else if isFiniteNumber(exp.metrics?.rmse)}
										<span title="RMSE">RMSE {formatNumber(exp.metrics.rmse, 4)}</span>
									{:else}
										<span class="text-ink-muted">—</span>
									{/if}
								</td>
								<td
									class="px-3 py-3 text-right font-num font-semibold whitespace-nowrap {isFiniteNumber(exp.metrics?.total_return)
										? exp.metrics.total_return >= 0
											? 'text-emerald'
											: 'text-rose'
										: 'text-ink-muted'}"
								>
									{formatPct(exp.metrics?.total_return, { isRatio: true, withSign: true })}
								</td>
								<td class="px-3 py-3 text-right font-num text-ink-secondary whitespace-nowrap">
									{formatPct(exp.metrics?.cagr, { isRatio: true, withSign: true })}
								</td>
								<td class="px-3 py-3 text-right font-num font-medium text-ink whitespace-nowrap">
									{formatNumber(exp.metrics?.sharpe, 2)}
								</td>
								<td class="px-3 py-3 text-right font-num text-rose whitespace-nowrap">
									{formatPct(exp.metrics?.max_drawdown, { isRatio: true })}
								</td>
								<td class="px-3 py-3 text-right font-num text-ink-secondary whitespace-nowrap">
									{formatPct(exp.metrics?.win_rate, { isRatio: true, decimals: 1 })}
								</td>
								<td class="px-3 py-3 text-right font-num text-ink-secondary whitespace-nowrap">
									{formatNumber(exp.metrics?.profit_factor, 2)}
								</td>
								<td class="px-3 py-3 text-right font-num text-ink-secondary whitespace-nowrap">
									{formatNumber(exp.metrics?.trades, 0)}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</div>

		<!-- Selected Experiment Detail -->
		{#if selectedExp}
			<div class="grid gap-5 lg:grid-cols-12">
				<div class="panel p-4 sm:p-5 space-y-4 lg:col-span-7">
					<div class="flex flex-wrap items-start justify-between gap-2">
						<div>
							<h2 class="text-sm font-semibold text-ink">
								Kurva Ekuitas — {selectedExp.name}
							</h2>
							<p class="mt-0.5 text-[11px] text-ink-muted font-num">
								Latih: {selectedExp.train_range || '—'} · Uji: {selectedExp.test_range || '—'}
							</p>
						</div>
						<span class="rounded border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-ink-muted">
							{selectedExp.id}
						</span>
					</div>

					<EquityCurveChart
						points={selectedExp.equity_curve ?? []}
						strategyLabel={selectedExp.name}
						benchmarkLabel="Benchmark"
						height={300}
					/>
				</div>

				<div class="panel overflow-hidden flex flex-col lg:col-span-5">
					<div class="flex items-center justify-between border-b border-hairline px-4 py-3">
						<h2 class="text-xs font-semibold text-ink uppercase tracking-wide">
							Fold Purged Walk-Forward
						</h2>
						<span class="font-num text-[11px] text-ink-muted">
							{(selectedExp.folds ?? []).length} fold
						</span>
					</div>

					{#if (selectedExp.folds ?? []).length === 0}
						<div class="flex-1 p-6 text-center text-xs text-ink-muted">
							Detail per-fold belum diekspor untuk eksperimen ini.
						</div>
					{:else}
						<div class="overflow-x-auto">
							<table class="w-full text-left text-xs">
								<thead class="border-b border-hairline bg-surface-elevated/60 text-[10px] text-ink-muted uppercase">
									<tr>
										<th class="px-3 py-2 font-medium">Fold</th>
										<th class="px-3 py-2 font-medium">Periode Uji</th>
										<th class="px-3 py-2 text-right font-medium">Skor</th>
										<th class="px-3 py-2 text-right font-medium">Return</th>
										<th class="px-3 py-2 text-right font-medium">Trade</th>
									</tr>
								</thead>
								<tbody class="divide-y divide-hairline font-num">
									{#each selectedExp.folds as fold (fold.fold)}
										<tr class="hover:bg-surface-hover/50">
											<td class="px-3 py-2 font-semibold text-ink">#{fold.fold}</td>
											<td class="px-3 py-2 text-[11px] text-ink-secondary whitespace-nowrap">
												{formatDateID(fold.test_start)} – {formatDateID(fold.test_end)}
											</td>
											<td class="px-3 py-2 text-right text-ink-secondary whitespace-nowrap">
												<span class="text-[10px] text-ink-muted uppercase mr-1">{fold.metric_name}</span>
												{formatNumber(fold.score, 3)}
											</td>
											<td
												class="px-3 py-2 text-right font-medium {isFiniteNumber(fold.return_pct)
													? fold.return_pct >= 0
														? 'text-emerald'
														: 'text-rose'
													: 'text-ink-muted'}"
											>
												{formatPct(fold.return_pct, { isRatio: true, withSign: true, decimals: 1 })}
											</td>
											<td class="px-3 py-2 text-right text-ink-muted">
												{formatNumber(fold.trades, 0)}
											</td>
										</tr>
									{/each}
								</tbody>
							</table>
						</div>
					{/if}
				</div>
			</div>
		{/if}

		<div class="flex items-start gap-2 rounded-lg border border-hairline bg-surface/60 px-3.5 py-2.5 text-[11px] text-ink-muted">
			<Info class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-muted" />
			<span>
				Hasil uji balik adalah simulasi historis berbasis data EOD dan tidak menjamin kinerja di masa depan.
				Bukan rekomendasi atau ajakan membeli/menjual saham.
			</span>
		</div>
	{/if}
</div>
