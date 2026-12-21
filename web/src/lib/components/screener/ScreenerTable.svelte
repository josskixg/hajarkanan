<script lang="ts">
	import type { ActiveModel, StockRow } from '$lib/types';
	import {
		formatNumber,
		formatPct,
		formatRupiahCompact,
		formatRupiahPrice,
		isFiniteNumber,
		labelTaskType
	} from '$lib/format';
	import ScoreBadge from '$lib/components/ScoreBadge.svelte';
	import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Loader2, Star } from 'lucide-svelte';

	interface Props {
		items: StockRow[];
		activeModels: ActiveModel[];
		total: number;
		limit: number;
		offset: number;
		sortBy: string;
		sortDir: 'asc' | 'desc';
		loading: boolean;
		togglingSymbol: string | null;
		onSort: (col: string) => void;
		onToggleWatch: (row: StockRow) => void;
		onPageChange: (newOffset: number) => void;
	}

	let {
		items,
		activeModels,
		total,
		limit,
		offset,
		sortBy,
		sortDir,
		loading,
		togglingSymbol,
		onSort,
		onToggleWatch,
		onPageChange
	}: Props = $props();

	const currentPage = $derived(Math.floor(offset / limit) + 1);
	const totalPages = $derived(Math.max(1, Math.ceil(total / limit)));

	function modelShortLabel(m: ActiveModel): string {
		if (m.name && m.name.length <= 16) return m.name;
		return m.target.replace(/^label_/, '').replace(/_/g, ' ');
	}
</script>

<div class="panel overflow-hidden relative">
	{#if loading}
		<div class="absolute inset-0 z-10 flex items-center justify-center bg-canvas/45 backdrop-blur-[1px]">
			<Loader2 class="h-5 w-5 animate-spin text-emerald" />
		</div>
	{/if}

	<div class="overflow-x-auto">
		<table class="w-full text-left text-xs border-collapse">
			<thead class="border-b border-hairline bg-surface-elevated/75 text-[11px] text-ink-muted uppercase tracking-wide">
				<tr>
					<th class="px-3 py-3 w-10 text-center" aria-label="Watchlist">★</th>
					<th class="px-3 py-3 font-medium">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('symbol')}>
							Kode
							{#if sortBy === 'symbol'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{:else}
								<ArrowUpDown class="h-3 w-3 opacity-40" />
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('close')}>
							Harga
							{#if sortBy === 'close'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('change_pct')}>
							%
							{#if sortBy === 'change_pct'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium whitespace-nowrap">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('value_idr')}>
							Nilai Transaksi
							{#if sortBy === 'value_idr'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium whitespace-nowrap">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('median_value_20d')}>
							Median 20H
							{#if sortBy === 'median_value_20d'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium whitespace-nowrap">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('foreign_net')}>
							Asing Bersih
							{#if sortBy === 'foreign_net'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					<th class="px-3 py-3 text-right font-medium whitespace-nowrap">
						<button type="button" class="inline-flex items-center gap-1 hover:text-ink" onclick={() => onSort('composite_score')}>
							Skor Komposit
							{#if sortBy === 'composite_score'}
								{#if sortDir === 'asc'}<ArrowUp class="h-3 w-3 text-emerald" />{:else}<ArrowDown class="h-3 w-3 text-emerald" />{/if}
							{/if}
						</button>
					</th>
					{#each activeModels.slice(0, 2) as model (model.id)}
						<th class="px-3 py-3 text-right font-medium whitespace-nowrap" title="{model.name} ({labelTaskType(model.task_type)})">
							{modelShortLabel(model)}
						</th>
					{/each}
					<th class="px-3 py-3 font-medium">Sinyal</th>
					<th class="px-3 py-3 font-medium text-center">Anomali</th>
				</tr>
			</thead>
			<tbody class="divide-y divide-hairline">
				{#each items as row (row.symbol)}
					<tr class="hover:bg-surface-hover/70 transition-colors">
						<td class="px-3 py-2.5 text-center">
							<button
								type="button"
								onclick={() => onToggleWatch(row)}
								disabled={togglingSymbol === row.symbol}
								aria-label={row.watched ? `Hapus ${row.symbol} dari watchlist` : `Tambah ${row.symbol} ke watchlist`}
								class="inline-flex h-7 w-7 items-center justify-center rounded-md hover:bg-surface-elevated transition-colors disabled:opacity-50"
							>
								<Star
									class="h-3.5 w-3.5 {row.watched ? 'fill-amber text-amber' : 'text-ink-muted hover:text-amber'}"
								/>
							</button>
						</td>

						<td class="px-3 py-2.5 whitespace-nowrap">
							<a href="/app/stocks/{row.symbol}" class="font-mono text-sm font-semibold text-ink hover:text-emerald transition-colors">
								{row.symbol}
							</a>
							<div class="mt-0.5 flex items-center gap-1">
								{#if row.is_suspended}
									<span class="rounded border border-rose/30 bg-rose/10 px-1 py-0 text-[9px] text-rose">Suspensi</span>
								{:else if !row.in_liquid_universe}
									<span class="rounded border border-hairline-strong bg-canvas px-1 py-0 text-[9px] text-ink-muted">Non-likuid</span>
								{/if}
							</div>
						</td>

						<td class="px-3 py-2.5 text-right font-num font-medium text-ink whitespace-nowrap">
							{formatRupiahPrice(row.close)}
						</td>

						<td
							class="px-3 py-2.5 text-right font-num font-semibold whitespace-nowrap {isFiniteNumber(row.change_pct)
								? row.change_pct > 0
									? 'text-emerald'
									: row.change_pct < 0
										? 'text-rose'
										: 'text-ink-secondary'
								: 'text-ink-muted'}"
						>
							{formatPct(row.change_pct, { withSign: true })}
						</td>

						<td class="px-3 py-2.5 text-right font-num text-ink-secondary whitespace-nowrap">
							{formatRupiahCompact(row.value_idr)}
						</td>

						<td class="px-3 py-2.5 text-right font-num text-ink-muted whitespace-nowrap">
							{formatRupiahCompact(row.median_value_20d)}
						</td>

						<td class="px-3 py-2.5 text-right whitespace-nowrap">
							{#if !row.foreign_available || !isFiniteNumber(row.foreign_net)}
								<span
									class="inline-flex items-center rounded border border-amber/25 bg-amber/10 px-1.5 py-0.5 text-[10px] text-amber"
									title="Data arus asing IDX belum tersedia"
								>
									Data IDX belum tersedia
								</span>
							{:else}
								<span
									class="font-num font-medium {row.foreign_net > 0
										? 'text-emerald'
										: row.foreign_net < 0
											? 'text-rose'
											: 'text-ink-secondary'}"
								>
									{formatRupiahCompact(row.foreign_net, true)}
								</span>
							{/if}
						</td>

						<td class="px-3 py-2.5 text-right whitespace-nowrap">
							<ScoreBadge score={row.composite_score} taskType="composite" compact />
						</td>

						{#each activeModels.slice(0, 2) as model (model.id)}
							<td class="px-3 py-2.5 text-right whitespace-nowrap">
								<ScoreBadge
									score={row.scores?.[model.id] ?? null}
									taskType={model.task_type}
									compact
								/>
							</td>
						{/each}

						<td class="px-3 py-2.5 whitespace-nowrap">
							<ScoreBadge signal={row.signal} compact />
						</td>

						<td class="px-3 py-2.5 text-center whitespace-nowrap">
							{#if row.anomaly_flag}
								<span class="inline-flex items-center rounded border border-amber/35 bg-amber/12 px-1.5 py-0.5 text-[10px] font-medium text-amber">
									Ya
								</span>
							{:else}
								<span class="text-ink-muted text-[11px]">—</span>
							{/if}
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>

	<div class="flex flex-col gap-2 border-t border-hairline bg-surface-elevated/40 px-4 py-3 text-xs text-ink-secondary sm:flex-row sm:items-center sm:justify-between">
		<div class="font-num">
			Menampilkan <span class="text-ink font-medium">{offset + 1}</span>–<span class="text-ink font-medium">{Math.min(offset + items.length, total)}</span>
			dari <span class="text-ink font-medium">{formatNumber(total, 0)}</span> emiten
		</div>
		<div class="flex items-center gap-2">
			<button
				type="button"
				class="btn-secondary py-1 px-2.5 text-xs"
				disabled={offset === 0 || loading}
				onclick={() => onPageChange(Math.max(0, offset - limit))}
			>
				<ChevronLeft class="h-3.5 w-3.5" />
				<span>Sebelumnya</span>
			</button>
			<span class="px-2 font-num text-[11px] text-ink-muted">
				Hal {currentPage} / {totalPages}
			</span>
			<button
				type="button"
				class="btn-secondary py-1 px-2.5 text-xs"
				disabled={offset + limit >= total || loading}
				onclick={() => onPageChange(offset + limit)}
			>
				<span>Berikutnya</span>
				<ChevronRight class="h-3.5 w-3.5" />
			</button>
		</div>
	</div>
</div>
