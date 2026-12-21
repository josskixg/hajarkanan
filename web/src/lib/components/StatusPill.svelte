<script lang="ts">
	interface Props {
		status: string | null | undefined;
		label?: string;
		size?: 'xs' | 'sm';
		dot?: boolean;
	}

	let { status, label, size = 'sm', dot = true }: Props = $props();

	const normalized = $derived((status ?? 'unknown').toLowerCase().trim());

	const tone = $derived.by(() => {
		if (['ok', 'ready', 'active', 'online', 'healthy', 'linked', 'success', 'enabled'].includes(normalized)) {
			return {
				bg: 'bg-emerald/12',
				border: 'border-emerald/30',
				text: 'text-emerald',
				dot: 'bg-emerald',
				defaultLabel: normalized === 'ready' ? 'Siap' : normalized === 'ok' ? 'Normal' : status ?? 'Aktif'
			};
		}
		if (['blocked', 'unavailable', 'warning', 'partial', 'degraded', 'pending', 'disabled'].includes(normalized)) {
			return {
				bg: 'bg-amber/12',
				border: 'border-amber/30',
				text: 'text-amber',
				dot: 'bg-amber',
				defaultLabel:
					normalized === 'blocked'
						? 'Diblokir'
						: normalized === 'unavailable'
							? 'Tidak Tersedia'
							: status ?? 'Peringatan'
			};
		}
		if (['error', 'failed', 'offline', 'down'].includes(normalized)) {
			return {
				bg: 'bg-rose/12',
				border: 'border-rose/30',
				text: 'text-rose',
				dot: 'bg-rose',
				defaultLabel: normalized === 'error' ? 'Error' : status ?? 'Gagal'
			};
		}
		return {
			bg: 'bg-surface-elevated',
			border: 'border-hairline-strong',
			text: 'text-ink-secondary',
			dot: 'bg-ink-muted',
			defaultLabel: status || 'Tidak diketahui'
		};
	});

	const sizeClass = $derived(
		size === 'xs' ? 'px-2 py-0.5 text-[11px] gap-1.5' : 'px-2.5 py-1 text-xs gap-1.5'
	);
</script>

<span
	class="inline-flex items-center rounded-full border font-medium whitespace-nowrap {sizeClass} {tone.bg} {tone.border} {tone.text}"
>
	{#if dot}
		<span class="h-1.5 w-1.5 shrink-0 rounded-full {tone.dot}"></span>
	{/if}
	<span>{label ?? tone.defaultLabel}</span>
</span>
