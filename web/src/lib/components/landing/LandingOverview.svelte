<script lang="ts">
	import type { PublicOverview } from '$lib/types';
	import {
		formatDateID,
		formatNumber,
		formatPct,
		formatRupiahCompact,
		formatRupiahPrice,
		isFiniteNumber
	} from '$lib/format';
	import ScoreBadge from '$lib/components/ScoreBadge.svelte';
	import { ArrowRight, LineChart } from 'lucide-svelte';

	interface Props {
		overview: PublicOverview | null;
		loading: boolean;
		error: string | null;
	}

	let { overview, loading, error }: Props = $props();

	const bt = $derived(overview?.backtest_summary ?? null);
	const signals = $derived(overview?.sample_top_signals ?? []);
</script>

<section id="ringkasan" class="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
	<div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between mb-6">
		<div>
			<h2 class="text-xl font-bold tracking-tight text-ink sm:text-2xl">
				Pratinjau Sinyal &amp; Ringkasan Uji Balik
			</h2>
			<p class="mt-1 text-sm text-ink-secondary">
				Data ditarik langsung dari <code class="rounded bg-surface px-1.5 py-0.5 font-mono text-xs text-ink-secondary">GET /api/v1/public/overview</code> tanpa angka tiruan.
			</p>
		</div>
		<a href="/app" class="inline-flex items-center gap-1.5 text-sm font-medium text-emerald hover:underline">
			<span>Buka screener lengkap</span>
			<ArrowRight class="h-4 w-4" />
		</a>
	</div>

	<div class="grid gap-6 lg:grid-cols-12">
		<div class="panel overflow-hidden lg:col-span-8">
			<div class="flex items-center justify-between border-b border-hairline px-4 py-3">
				<span class="text-xs font-semibold text-ink uppercase tracking-wide">
					Sampel Sinyal Teratas
				</span>
				{#if overview?.as_of_date}
					<span class="font-num text-[11px] text-ink-muted">
						per {formatDateID(overview.as_of_date)}
					</span>
				{/if}
			</div>

			{#if loading}
				<div class="p-6 space-y-3">
					{#each [0, 1, 2, 3] as idx (idx)}
						<div class="h-10 animate-pulse rounded bg-canvas/60"></div>
					{/each}
				</div>
			{:else if error}
				<div class="p-8 text-center text-xs text-ink-secondary">
					Menunggu koneksi ke API backend Go untuk menampilkan pratinjau sinyal.
				</div>
			{:else if signals.length === 0}
				<div class="p-8 text-center">
					<p class="text-sm font-medium text-ink">Belum ada sinyal teratas yang dipublikasikan</p>
					<p class="mt-1 text-xs text-ink-muted">
						Jalankan pipeline Python (<code class="font-mono text-ink-secondary">feature_snapshot.json</code>) dan aktifkan model ONNX agar pratinjau muncul di sini.
					</p>
				</div>
			{:else}
				<div class="overflow-x-auto">
					<table class="w-full text-left text-xs">
						<thead class="border-b border-hairline bg-surface-elevated/50 text-[11px] text-ink-muted uppercase">
							<tr>
								<th class="px-4 py-2.5 font-medium">Kode</th>
								<th class="px-4 py-2.5 text-right font-medium">Harga</th>
								<th class="px-4 py-2.5 text-right font-medium">%</th>
								<th class="px-4 py-2.5 text-right font-medium">Nilai Transaksi</th>
								<th class="px-4 py-2.5 text-right font-medium">Skor Komposit</th>
								<th class="px-4 py-2.5 font-medium">Sinyal</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-hairline">
							{#each signals as row (row.symbol)}
								<tr class="hover:bg-surface-hover/60 transition-colors">
									<td class="px-4 py-2.5">
										<a href="/app/stocks/{row.symbol}" class="font-mono font-semibold text-ink hover:text-emerald">
											{row.symbol}
										</a>
										{#if !row.foreign_available}
											<span class="ml-1.5 rounded border border-amber/25 bg-amber/10 px-1 py-0.5 text-[9px] text-amber" title="Data IDX belum tersedia">
												No IDX
											</span>
										{/if}
									</td>
									<td class="px-4 py-2.5 text-right font-num text-ink">
										{formatRupiahPrice(row.close)}
									</td>
									<td
										class="px-4 py-2.5 text-right font-num font-medium {isFiniteNumber(row.change_pct)
											? row.change_pct > 0
												? 'text-emerald'
												: row.change_pct < 0
													? 'text-rose'
													: 'text-ink-secondary'
											: 'text-ink-muted'}"
									>
										{formatPct(row.change_pct, { withSign: true })}
									</td>
									<td class="px-4 py-2.5 text-right font-num text-ink-secondary">
										{formatRupiahCompact(row.value_idr)}
									</td>
									<td class="px-4 py-2.5 text-right">
										<ScoreBadge score={row.composite_score} compact />
									</td>
									<td class="px-4 py-2.5">
										<ScoreBadge signal={row.signal} anomaly={row.anomaly_flag} compact />
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</div>

		<div class="panel flex flex-col lg:col-span-4">
			<div class="border-b border-hairline px-4 py-3">
				<span class="text-xs font-semibold text-ink uppercase tracking-wide">
					Ringkasan Uji Balik Aktif
				</span>
			</div>
			<div class="flex-1 p-4">
				{#if bt}
					<div class="space-y-4">
						<div>
							<div class="text-sm font-semibold text-ink">
								{bt.model_name || bt.model_id || 'Model Aktif'}
							</div>
							<div class="mt-0.5 text-xs text-ink-muted">
								{bt.algorithm || '—'} · {bt.target || '—'}
							</div>
						</div>

						<div class="grid grid-cols-2 gap-2.5">
							<div class="rounded-lg border border-hairline bg-canvas/60 p-2.5">
								<div class="text-[10px] text-ink-muted uppercase">Total Return</div>
								<div class="mt-0.5 font-num text-sm font-semibold {isFiniteNumber(bt.total_return) && bt.total_return < 0 ? 'text-rose' : 'text-emerald'}">
									{formatPct(bt.total_return, { isRatio: true, withSign: true })}
								</div>
							</div>
							<div class="rounded-lg border border-hairline bg-canvas/60 p-2.5">
								<div class="text-[10px] text-ink-muted uppercase">Sharpe</div>
								<div class="mt-0.5 font-num text-sm font-semibold text-ink">
									{formatNumber(bt.sharpe, 2)}
								</div>
							</div>
							<div class="rounded-lg border border-hairline bg-canvas/60 p-2.5">
								<div class="text-[10px] text-ink-muted uppercase">Max Drawdown</div>
								<div class="mt-0.5 font-num text-sm font-semibold text-rose">
									{formatPct(bt.max_drawdown, { isRatio: true })}
								</div>
							</div>
							<div class="rounded-lg border border-hairline bg-canvas/60 p-2.5">
								<div class="text-[10px] text-ink-muted uppercase">Win Rate</div>
								<div class="mt-0.5 font-num text-sm font-semibold text-ink">
									{formatPct(bt.win_rate, { isRatio: true, decimals: 1 })}
								</div>
							</div>
						</div>

						<div class="text-[11px] text-ink-muted space-y-1 border-t border-hairline pt-3">
							<div class="flex justify-between">
								<span>Jumlah Transaksi</span>
								<span class="font-num text-ink-secondary">{formatNumber(bt.trades, 0)}</span>
							</div>
							{#if bt.test_range}
								<div class="flex justify-between">
									<span>Periode Uji</span>
									<span class="font-num text-ink-secondary">{bt.test_range}</span>
								</div>
							{/if}
						</div>
					</div>
				{:else}
					<div class="flex h-full flex-col items-center justify-center py-8 text-center">
						<LineChart class="h-8 w-8 text-ink-muted mb-2.5" />
						<p class="text-xs font-medium text-ink">Ringkasan uji balik belum tersedia</p>
						<p class="mt-1 text-[11px] leading-relaxed text-ink-muted">
							Hasil walk-forward backtest (fee beli 0,15% / jual 0,25%, fraksi harga &amp; lot BEI)
							akan muncul setelah eksperimen selesai diekspor.
						</p>
					</div>
				{/if}
			</div>
		</div>
	</div>
</section>
