<script lang="ts">
	import { Search, Star } from 'lucide-svelte';

	interface Props {
		searchQuery: string;
		onlyLiquid: boolean;
		onlyWatched: boolean;
		minValue: number;
		limit: number;
		onSearchInput: (val: string) => void;
		onToggleLiquid: () => void;
		onToggleWatched: () => void;
		onMinValueChange: (val: number) => void;
		onLimitChange: (val: number) => void;
	}

	let {
		searchQuery,
		onlyLiquid,
		onlyWatched,
		minValue,
		limit,
		onSearchInput,
		onToggleLiquid,
		onToggleWatched,
		onMinValueChange,
		onLimitChange
	}: Props = $props();

	const minValuePresets = [
		{ label: 'Semua', value: 0 },
		{ label: '≥ Rp 1 M', value: 1_000_000_000 },
		{ label: '≥ Rp 5 M', value: 5_000_000_000 },
		{ label: '≥ Rp 10 M', value: 10_000_000_000 },
		{ label: '≥ Rp 50 M', value: 50_000_000_000 }
	];
</script>

<div class="panel p-3.5 space-y-3">
	<div class="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
		<div class="relative flex-1 max-w-md">
			<Search class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted" />
			<input
				type="search"
				value={searchQuery}
				oninput={(e) => onSearchInput((e.currentTarget as HTMLInputElement).value)}
				placeholder="Cari kode emiten (contoh: BBCA, BMRI, TLKM)…"
				class="input-field pl-9 py-2 text-xs font-mono"
			/>
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<button
				type="button"
				onclick={onToggleLiquid}
				class="rounded-full border px-3 py-1.5 text-xs font-medium transition-colors {onlyLiquid
					? 'border-emerald/45 bg-emerald/15 text-emerald'
					: 'border-hairline-strong bg-canvas text-ink-secondary hover:text-ink'}"
			>
				Hanya Likuid
			</button>

			<button
				type="button"
				onclick={onToggleWatched}
				class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors {onlyWatched
					? 'border-amber/45 bg-amber/15 text-amber'
					: 'border-hairline-strong bg-canvas text-ink-secondary hover:text-ink'}"
			>
				<Star class="h-3.5 w-3.5 {onlyWatched ? 'fill-amber' : ''}" />
				<span>Hanya Watchlist</span>
			</button>
		</div>
	</div>

	<div class="flex flex-wrap items-center gap-2 border-t border-hairline pt-2.5 text-[11px]">
		<span class="text-ink-muted mr-1">Min Nilai Transaksi:</span>
		{#each minValuePresets as preset (preset.value)}
			<button
				type="button"
				onclick={() => onMinValueChange(preset.value)}
				class="rounded-md border px-2.5 py-1 font-num transition-colors {minValue === preset.value
					? 'border-emerald/40 bg-emerald/12 text-emerald font-semibold'
					: 'border-hairline bg-canvas/70 text-ink-secondary hover:border-hairline-strong hover:text-ink'}"
			>
				{preset.label}
			</button>
		{/each}

		<div class="ml-auto flex items-center gap-1.5 text-ink-muted">
			<span>Baris:</span>
			<select
				aria-label="Jumlah baris per halaman"
				class="rounded border border-hairline-strong bg-canvas px-2 py-0.5 text-[11px] font-num text-ink"
				value={limit}
				onchange={(e) => onLimitChange(Number((e.currentTarget as HTMLSelectElement).value))}
			>
				<option value={25}>25</option>
				<option value={50}>50</option>
				<option value={100}>100</option>
			</select>
		</div>
	</div>
</div>
