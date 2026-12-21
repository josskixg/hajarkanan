<script lang="ts">
	import { formatScore, isFiniteNumber, labelSignalText } from '$lib/format';

	interface Props {
		score?: number | null;
		signal?: string | null;
		taskType?: string;
		anomaly?: boolean;
		compact?: boolean;
	}

	let { score = null, signal = null, taskType = 'composite', anomaly = false, compact = false }: Props = $props();

	const tone = $derived.by(() => {
		if (anomaly) {
			return {
				classes: 'bg-amber/12 border-amber/35 text-amber',
				label: signal ? labelSignalText(signal) : 'Anomali'
			};
		}

		const s = (signal ?? '').toLowerCase();
		if (s.includes('buy') || s.includes('bull') || s.includes('haka') || s.includes('kuat positif')) {
			return {
				classes: 'bg-emerald/12 border-emerald/35 text-emerald',
				label: labelSignalText(signal)
			};
		}
		if (s.includes('sell') || s.includes('bear') || s.includes('dist') || s.includes('negatif')) {
			return {
				classes: 'bg-rose/12 border-rose/35 text-rose',
				label: labelSignalText(signal)
			};
		}
		if (s.includes('anom')) {
			return {
				classes: 'bg-amber/12 border-amber/35 text-amber',
				label: labelSignalText(signal)
			};
		}
		if (s.includes('neutral') || s.includes('netral') || s.includes('hold')) {
			return {
				classes: 'bg-surface-elevated border-hairline-strong text-ink-secondary',
				label: labelSignalText(signal)
			};
		}

		if (isFiniteNumber(score)) {
			if (taskType === 'classification' || taskType === 'composite') {
				if (score >= 0.62) {
					return { classes: 'bg-emerald/12 border-emerald/35 text-emerald', label: '' };
				}
				if (score <= 0.38) {
					return { classes: 'bg-rose/12 border-rose/35 text-rose', label: '' };
				}
			}
			if (taskType === 'regression' || taskType === 'ranking') {
				if (score > 0.01) {
					return { classes: 'bg-emerald/12 border-emerald/35 text-emerald', label: '' };
				}
				if (score < -0.01) {
					return { classes: 'bg-rose/12 border-rose/35 text-rose', label: '' };
				}
			}
		}

		return {
			classes: 'bg-surface-elevated border-hairline text-ink-secondary',
			label: signal ? labelSignalText(signal) : ''
		};
	});

	const hasValue = $derived(isFiniteNumber(score) || Boolean(signal) || anomaly);
</script>

{#if !hasValue}
	<span class="text-ink-muted font-num text-xs">—</span>
{:else}
	<span
		class="inline-flex items-center gap-1.5 rounded-md border whitespace-nowrap {compact ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs'} font-medium {tone.classes}"
	>
		{#if isFiniteNumber(score)}
			<span class="font-num">{formatScore(score, taskType === 'classification' ? 3 : 2)}</span>
		{/if}
		{#if tone.label && (!compact || !isFiniteNumber(score))}
			<span class="truncate max-w-[140px]">{tone.label}</span>
		{/if}
	</span>
{/if}
