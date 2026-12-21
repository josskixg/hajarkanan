<script lang="ts">
	import type { PipelineStatus } from '$lib/types';
	import {
		formatDateID,
		formatDateTimeWIB,
		formatNumber,
		formatPct,
		formatRupiahCompact
	} from '$lib/format';
	import StatusPill from '$lib/components/StatusPill.svelte';
	import { Activity, AlertTriangle, Database } from 'lucide-svelte';

	interface Props {
		pipeline: PipelineStatus | null;
	}

	let { pipeline }: Props = $props();

	const sources = $derived(pipeline?.sources ?? []);
	const warnings = $derived(pipeline?.warnings ?? []);
</script>

<div class="space-y-5">
	<div class="panel p-5 space-y-4">
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div class="flex items-center gap-2">
				<Database class="h-4.5 w-4.5 text-emerald" />
				<h2 class="text-sm font-semibold text-ink">Pipeline &amp; Cakupan Dataset</h2>
			</div>
			{#if pipeline?.generated_at}
				<span class="font-num text-[11px] text-ink-muted">
					Terakhir: {formatDateTimeWIB(pipeline.generated_at)}
				</span>
			{/if}
		</div>

		{#if !pipeline}
			<p class="text-xs text-ink-muted">
				File <code class="font-mono">pipeline_status.json</code> belum tersedia. Jalankan pipeline Python untuk mengisi metrik ini.
			</p>
		{:else}
			<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
				<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
					<div class="text-[11px] text-ink-muted">Rentang Tanggal</div>
					<div class="mt-1 font-num text-xs font-semibold text-ink">
						{formatDateID(pipeline.date_min)} — {formatDateID(pipeline.date_max)}
					</div>
					<div class="mt-0.5 text-[10px] text-ink-muted">As of: {formatDateID(pipeline.as_of_date)}</div>
				</div>
				<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
					<div class="text-[11px] text-ink-muted">Emiten Likuid / Total</div>
					<div class="mt-1 font-num text-sm font-semibold text-emerald">
						{formatNumber(pipeline.liquid_symbols, 0)}
						<span class="text-xs font-normal text-ink-muted">/ {formatNumber(pipeline.total_symbols, 0)}</span>
					</div>
					<div class="mt-0.5 text-[10px] text-ink-muted">
						Min median {pipeline.liquidity_window_days ?? 20}H: {formatRupiahCompact(pipeline.min_median_value_idr)}
					</div>
				</div>
				<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
					<div class="text-[11px] text-ink-muted">Baris Likuid / Total</div>
					<div class="mt-1 font-num text-sm font-semibold text-ink">
						{formatNumber(pipeline.liquid_rows, 0)}
						<span class="text-xs font-normal text-ink-muted">/ {formatNumber(pipeline.total_rows, 0)}</span>
					</div>
					<div class="mt-0.5 text-[10px] text-ink-muted">Tahap terakhir: {pipeline.last_step || '—'}</div>
				</div>
				<div class="rounded-lg border border-hairline bg-canvas/60 p-3 space-y-2">
					<div>
						<div class="flex justify-between text-[10.5px]">
							<span class="text-ink-muted">Asing IDX</span>
							<span class="font-num {(pipeline.foreign_available_pct ?? 0) > 0 ? 'text-emerald' : 'text-amber'}">
								{formatPct(pipeline.foreign_available_pct, { decimals: 1 })}
							</span>
						</div>
						<div class="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-surface">
							<div
								class="h-full rounded-full {(pipeline.foreign_available_pct ?? 0) > 0 ? 'bg-emerald' : 'bg-amber/60'}"
								style="width: {Math.max(0, Math.min(100, pipeline.foreign_available_pct ?? 0))}%"
							></div>
						</div>
					</div>
					<div>
						<div class="flex justify-between text-[10.5px]">
							<span class="text-ink-muted">Frekuensi IDX</span>
							<span class="font-num {(pipeline.frequency_available_pct ?? 0) > 0 ? 'text-emerald' : 'text-amber'}">
								{formatPct(pipeline.frequency_available_pct, { decimals: 1 })}
							</span>
						</div>
						<div class="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-surface">
							<div
								class="h-full rounded-full {(pipeline.frequency_available_pct ?? 0) > 0 ? 'bg-emerald' : 'bg-amber/60'}"
								style="width: {Math.max(0, Math.min(100, pipeline.frequency_available_pct ?? 0))}%"
							></div>
						</div>
					</div>
				</div>
			</div>

			{#if warnings.length > 0}
				<div class="rounded-lg border border-amber/30 bg-amber/8 p-3.5 space-y-1.5">
					<div class="flex items-center gap-1.5 text-xs font-semibold text-amber">
						<AlertTriangle class="h-3.5 w-3.5" />
						<span>Peringatan Data ({warnings.length})</span>
					</div>
					<ul class="space-y-1 text-xs text-amber/90 list-disc list-inside">
						{#each warnings as w, idx (idx)}
							<li>{w}</li>
						{/each}
					</ul>
				</div>
			{/if}
		{/if}
	</div>

	<div class="panel p-5 space-y-3">
		<div class="flex items-center gap-2">
			<Activity class="h-4.5 w-4.5 text-sky" />
			<h2 class="text-sm font-semibold text-ink">Kesehatan Sumber Data</h2>
		</div>

		{#if sources.length === 0}
			<p class="text-xs text-ink-muted">Belum ada catatan pemeriksaan sumber data.</p>
		{:else}
			<div class="grid gap-3 md:grid-cols-2">
				{#each sources as src (src.name)}
					<div class="panel-subtle p-3.5 space-y-2">
						<div class="flex items-center justify-between gap-2">
							<span class="font-mono text-xs font-semibold text-ink">{src.name}</span>
							<StatusPill status={src.status} size="xs" />
						</div>
						<p class="text-xs leading-relaxed text-ink-secondary">{src.detail}</p>
						<div class="text-[10.5px] font-num text-ink-muted">
							Dicek: {formatDateTimeWIB(src.last_checked)}
						</div>
					</div>
				{/each}
			</div>
		{/if}

		<div class="rounded-lg border border-hairline-strong bg-canvas/70 px-3.5 py-2.5 text-[11px] leading-relaxed text-ink-secondary">
			<strong class="text-ink">Tip Impor Manual IDX:</strong> Jika <code class="font-mono text-amber">idx_public</code> diblokir (HTTP 403),
			ekspor Ringkasan Saham (CSV/JSON) dengan kolom <code class="font-mono text-ink">frequency, foreign_buy, foreign_sell, value, volume</code>
			ke folder <code class="font-mono text-ink">data/raw/idx_summary_imports/</code> lalu jalankan ulang pipeline Python.
		</div>
	</div>
</div>
