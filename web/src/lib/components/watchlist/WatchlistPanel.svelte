<script lang="ts">
	import type { WatchlistItem } from '$lib/types';
	import { formatPct, formatRupiahCompact, formatRupiahPrice, isFiniteNumber } from '$lib/format';
	import ScoreBadge from '$lib/components/ScoreBadge.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import { AlertCircle, Loader2, Plus, RefreshCw, Trash2 } from 'lucide-svelte';

	interface Props {
		items: WatchlistItem[];
		loading: boolean;
		error: string | null;
		adding: boolean;
		addError: string | null;
		removingSymbol: string | null;
		onReload: () => void;
		onAdd: (symbol: string, notes: string) => Promise<boolean>;
		onRemove: (symbol: string) => void;
	}

	let {
		items,
		loading,
		error,
		adding,
		addError,
		removingSymbol,
		onReload,
		onAdd,
		onRemove
	}: Props = $props();

	let newSymbol = $state('');
	let newNotes = $state('');
	let localError = $state<string | null>(null);

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		localError = null;
		const sym = newSymbol.trim().toUpperCase();
		if (!sym) {
			localError = 'Masukkan kode emiten (contoh: BBCA).';
			return;
		}
		if (!/^[A-Z0-9]{2,10}$/.test(sym)) {
			localError = 'Format kode emiten tidak valid (huruf/angka, tanpa spasi).';
			return;
		}
		const ok = await onAdd(sym, newNotes);
		if (ok) {
			newSymbol = '';
			newNotes = '';
		}
	}
</script>

<div class="space-y-4">
	<form class="panel p-4 space-y-3" onsubmit={handleSubmit} novalidate>
		<h2 class="text-xs font-semibold text-ink uppercase tracking-wide">Tambah Emiten ke Watchlist</h2>
		{#if localError || addError}
			<div class="flex items-start gap-2 rounded-lg border border-rose/35 bg-rose/10 px-3 py-2 text-xs text-rose">
				<AlertCircle class="mt-0.5 h-3.5 w-3.5 shrink-0" />
				<span>{localError || addError}</span>
			</div>
		{/if}
		<div class="flex flex-col gap-2.5 sm:flex-row">
			<input
				type="text"
				bind:value={newSymbol}
				placeholder="Kode (BBCA)"
				maxlength="10"
				class="input-field font-mono uppercase sm:w-36 text-xs"
				aria-label="Kode saham"
			/>
			<input
				type="text"
				bind:value={newNotes}
				placeholder="Catatan opsional (misal: pantau breakout)"
				class="input-field flex-1 text-xs"
				aria-label="Catatan watchlist"
			/>
			<button type="submit" disabled={adding} class="btn-primary text-xs whitespace-nowrap">
				{#if adding}
					<Loader2 class="h-3.5 w-3.5 animate-spin" />
				{:else}
					<Plus class="h-3.5 w-3.5" />
				{/if}
				<span>Tambah</span>
			</button>
		</div>
	</form>

	{#if error}
		<EmptyState variant="error" title="Gagal memuat watchlist" description={error} onRetry={onReload} />
	{:else if loading}
		<div class="panel p-8 flex items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-4 w-4 animate-spin text-emerald" />
			<span>Memuat daftar pantauan…</span>
		</div>
	{:else if items.length === 0}
		<EmptyState
			title="Watchlist Anda masih kosong"
			description="Tambahkan kode saham melalui formulir di atas atau klik ikon bintang (★) di halaman Screener Harian."
		/>
	{:else}
		<div class="panel overflow-hidden">
			<div class="flex items-center justify-between border-b border-hairline px-4 py-3">
				<span class="text-xs font-semibold text-ink uppercase tracking-wide">
					Emiten Dipantau ({items.length})
				</span>
				<button type="button" class="text-[11px] text-ink-secondary hover:text-ink inline-flex items-center gap-1" onclick={onReload}>
					<RefreshCw class="h-3 w-3" />
					<span>Segarkan</span>
				</button>
			</div>
			<div class="overflow-x-auto">
				<table class="w-full text-left text-xs">
					<thead class="border-b border-hairline bg-surface-elevated/60 text-[10.5px] text-ink-muted uppercase">
						<tr>
							<th class="px-4 py-2.5 font-medium">Kode / Catatan</th>
							<th class="px-3 py-2.5 text-right font-medium">Harga</th>
							<th class="px-3 py-2.5 text-right font-medium">%</th>
							<th class="px-3 py-2.5 text-right font-medium">Nilai</th>
							<th class="px-3 py-2.5 text-right font-medium">Skor</th>
							<th class="px-3 py-2.5 font-medium">Sinyal</th>
							<th class="px-3 py-2.5 text-right font-medium">Aksi</th>
						</tr>
					</thead>
					<tbody class="divide-y divide-hairline">
						{#each items as item (item.symbol)}
							<tr class="hover:bg-surface-hover/60 transition-colors">
								<td class="px-4 py-2.5">
									<a href="/app/stocks/{item.symbol}" class="font-mono text-sm font-semibold text-ink hover:text-emerald">
										{item.symbol}
									</a>
									{#if item.notes}
										<div class="mt-0.5 text-[11px] text-ink-muted max-w-[200px] truncate" title={item.notes}>
											{item.notes}
										</div>
									{/if}
								</td>
								<td class="px-3 py-2.5 text-right font-num text-ink whitespace-nowrap">
									{formatRupiahPrice(item.latest?.close)}
								</td>
								<td
									class="px-3 py-2.5 text-right font-num font-semibold whitespace-nowrap {isFiniteNumber(item.latest?.change_pct)
										? item.latest.change_pct > 0
											? 'text-emerald'
											: item.latest.change_pct < 0
												? 'text-rose'
												: 'text-ink-secondary'
										: 'text-ink-muted'}"
								>
									{formatPct(item.latest?.change_pct, { withSign: true })}
								</td>
								<td class="px-3 py-2.5 text-right font-num text-ink-secondary whitespace-nowrap">
									{formatRupiahCompact(item.latest?.value_idr)}
								</td>
								<td class="px-3 py-2.5 text-right whitespace-nowrap">
									<ScoreBadge score={item.latest?.composite_score} compact />
								</td>
								<td class="px-3 py-2.5 whitespace-nowrap">
									<ScoreBadge signal={item.latest?.signal} anomaly={item.latest?.anomaly_flag} compact />
								</td>
								<td class="px-3 py-2.5 text-right">
									<button
										type="button"
										onclick={() => onRemove(item.symbol)}
										disabled={removingSymbol === item.symbol}
										title="Hapus {item.symbol}"
										class="inline-flex h-7 w-7 items-center justify-center rounded-md border border-transparent text-ink-muted hover:border-rose/35 hover:bg-rose/10 hover:text-rose transition-colors disabled:opacity-40"
									>
										{#if removingSymbol === item.symbol}
											<Loader2 class="h-3.5 w-3.5 animate-spin" />
										{:else}
											<Trash2 class="h-3.5 w-3.5" />
										{/if}
									</button>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</div>
	{/if}
</div>
