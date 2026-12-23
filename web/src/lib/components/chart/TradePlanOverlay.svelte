<script lang="ts">
	import type { TradeLevels } from '$lib/tradePlan';
	import { formatNumber } from '$lib/format';

	interface Props {
		levels: TradeLevels;
		padLeft: number;
		padRight: number;
		width: number;
		yPrice: (p: number) => number;
	}

	let { levels, padLeft, padRight, width, yPrice }: Props = $props();

	const plotEnd = $derived(width - padRight);
	const specs = $derived([
		{ key: 'TP2', price: levels.tp2, color: '#22c55e', dash: '', y: yPrice(levels.tp2) },
		{ key: 'TP1', price: levels.tp1, color: '#089981', dash: '5 4', y: yPrice(levels.tp1) },
		{ key: 'BEP', price: levels.bep, color: '#f59e0b', dash: '2 3', y: yPrice(levels.bep) },
		{ key: 'ENT', price: levels.entry, color: '#2962ff', dash: '', y: yPrice(levels.entry) },
		{ key: 'SL', price: levels.sl, color: '#f23645', dash: '5 4', y: yPrice(levels.sl) }
	]);
	const yEntry = $derived(yPrice(levels.entry));
	const yTop = $derived(yPrice(Math.max(levels.tp1, levels.tp2)));
	const ySl = $derived(yPrice(levels.sl));
</script>

{#if levels.tp2 > levels.entry}
	<rect
		x={padLeft}
		y={Math.min(yTop, yEntry)}
		width={Math.max(0, plotEnd - padLeft)}
		height={Math.max(0, Math.abs(yEntry - yTop))}
		fill="rgba(8, 153, 129, 0.10)"
	/>
{/if}
{#if levels.sl < levels.entry}
	<rect
		x={padLeft}
		y={Math.min(yEntry, ySl)}
		width={Math.max(0, plotEnd - padLeft)}
		height={Math.max(0, Math.abs(ySl - yEntry))}
		fill="rgba(242, 54, 69, 0.11)"
	/>
{/if}

{#each specs as s (s.key)}
	<line
		x1={padLeft}
		y1={s.y}
		x2={plotEnd}
		y2={s.y}
		stroke={s.color}
		stroke-width={s.key === 'ENT' ? '1.8' : '1.3'}
		stroke-dasharray={s.dash}
	/>
	<rect x={plotEnd + 2} y={s.y - 8} width={padRight - 4} height="16" rx="3" fill={s.color} />
	<text
		x={plotEnd + 6}
		y={s.y + 3.2}
		fill="#ffffff"
		font-size="9.5"
		font-weight="700"
		font-family="JetBrains Mono, monospace"
	>
		{s.key} {formatNumber(s.price, 0)}
	</text>
{/each}
