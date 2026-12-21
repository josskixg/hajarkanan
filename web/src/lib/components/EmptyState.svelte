<script lang="ts">
	import type { Snippet } from 'svelte';
	import { AlertTriangle, Database, RefreshCw } from 'lucide-svelte';

	interface Props {
		title: string;
		description?: string;
		variant?: 'empty' | 'error' | 'warning';
		onRetry?: () => void;
		retryLabel?: string;
		actions?: Snippet;
	}

	let {
		title,
		description,
		variant = 'empty',
		onRetry,
		retryLabel = 'Coba Lagi',
		actions
	}: Props = $props();

	const iconTone = $derived(
		variant === 'error'
			? 'text-rose bg-rose/10 border-rose/25'
			: variant === 'warning'
				? 'text-amber bg-amber/10 border-amber/25'
				: 'text-ink-muted bg-surface-elevated border-hairline-strong'
	);
</script>

<div class="panel flex flex-col items-center justify-center px-6 py-10 text-center">
	<div class="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border {iconTone}">
		{#if variant === 'empty'}
			<Database class="h-5 w-5" />
		{:else}
			<AlertTriangle class="h-5 w-5" />
		{/if}
	</div>
	<h3 class="text-sm font-semibold text-ink">{title}</h3>
	{#if description}
		<p class="mt-1.5 max-w-md text-xs leading-relaxed text-ink-secondary">{description}</p>
	{/if}
	{#if onRetry || actions}
		<div class="mt-4 flex flex-wrap items-center justify-center gap-2">
			{#if onRetry}
				<button type="button" class="btn-secondary" onclick={onRetry}>
					<RefreshCw class="h-3.5 w-3.5" />
					<span>{retryLabel}</span>
				</button>
			{/if}
			{#if actions}
				{@render actions()}
			{/if}
		</div>
	{/if}
</div>
