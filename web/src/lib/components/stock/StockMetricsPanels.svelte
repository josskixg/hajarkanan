<script lang="ts">
	import type { ActiveModel, StockRow } from '$lib/types';
	import {
		formatFeatureValue,
		formatScore,
		humanizeFeatureName,
		labelTaskType
	} from '$lib/format';
	import ScoreBadge from '$lib/components/ScoreBadge.svelte';
	import { Cpu, SlidersHorizontal } from 'lucide-svelte';

	interface Props {
		latest: StockRow | null;
		activeModels: ActiveModel[];
	}

	let { latest, activeModels }: Props = $props();

	const scoreEntries = $derived.by(() => {
		const scores = latest?.scores ?? {};
		return Object.entries(scores).map(([id, value]) => {
			const meta = activeModels.find((m) => m.id === id);
			return {
				id,
				name: meta?.name ?? id,
				target: meta?.target ?? '—',
				algorithm: meta?.algorithm ?? '—',
				taskType: meta?.task_type ?? 'classification',
				score: value
			};
		});
	});

	const featureEntries = $derived.by(() => {
		const f = latest?.features;
		if (!f) return [];
		return Object.entries(f).sort(([a], [b]) => a.localeCompare(b));
	});
</script>

<div class="panel p-4 sm:p-5 space-y-3">
	<div class="flex items-center gap-2">
		<Cpu class="h-4 w-4 text-emerald" />
		<h2 class="text-sm font-semibold text-ink">Rincian Skor Model ML Aktif</h2>
	</div>

	{#if scoreEntries.length === 0}
		<p class="text-xs text-ink-muted">
			Belum ada skor model aktif untuk emiten ini (pastikan runtime ONNX dan model aktif sudah dimuat).
		</p>
	{:else}
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
			{#each scoreEntries as entry (entry.id)}
				<div class="panel-subtle p-3.5 flex flex-col gap-2">
					<div class="flex items-start justify-between gap-2">
						<div class="min-w-0">
							<div class="truncate text-xs font-semibold text-ink">{entry.name}</div>
							<div class="mt-0.5 text-[11px] text-ink-muted truncate">
								{entry.algorithm} · {labelTaskType(entry.taskType)}
							</div>
						</div>
						<ScoreBadge score={entry.score} taskType={entry.taskType} />
					</div>
					<div class="flex items-center justify-between border-t border-hairline pt-2 text-[10px] text-ink-muted">
						<span class="font-mono truncate">{entry.target}</span>
						<span class="font-num">{formatScore(entry.score, 4)}</span>
					</div>
				</div>
			{/each}
		</div>
	{/if}
</div>

<div class="panel p-4 sm:p-5 space-y-3">
	<div class="flex items-center justify-between gap-2">
		<div class="flex items-center gap-2">
			<SlidersHorizontal class="h-4 w-4 text-sky" />
			<h2 class="text-sm font-semibold text-ink">Fitur Kuantitatif (Point-in-Time)</h2>
		</div>
		<span class="text-[11px] text-ink-muted font-num">{featureEntries.length} fitur</span>
	</div>

	{#if featureEntries.length === 0}
		<p class="text-xs text-ink-muted">
			Fitur hasil rekayasa belum tersedia pada snapshot untuk emiten ini.
		</p>
	{:else}
		<div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
			{#each featureEntries as [key, val] (key)}
				<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
					<div class="truncate text-[10px] text-ink-muted" title={key}>
						{humanizeFeatureName(key)}
					</div>
					<div class="mt-0.5 font-num text-xs font-medium {val === null || val === undefined ? 'text-ink-muted' : 'text-ink'}">
						{formatFeatureValue(val)}
					</div>
				</div>
			{/each}
		</div>
	{/if}
</div>
