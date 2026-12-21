<script lang="ts">
	import type { Snippet } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { auth } from '$lib/auth.svelte';
	import AppShell from '$lib/components/AppShell.svelte';
	import { BarChart3, Loader2 } from 'lucide-svelte';

	interface Props {
		children: Snippet;
	}

	let { children }: Props = $props();
	let checking = $state(true);

	onMount(async () => {
		const user = await auth.refresh(true);
		if (!user) {
			const next = encodeURIComponent(page.url.pathname + page.url.search);
			await goto(`/login?next=${next}`, { replaceState: true });
			return;
		}
		checking = false;
	});
</script>

{#if checking || (!auth.isAuthenticated && auth.loading)}
	<div class="min-h-dvh bg-canvas flex flex-col items-center justify-center px-4 text-center">
		<div class="mb-4 flex h-12 w-12 items-center justify-center rounded-xl border border-emerald/35 bg-emerald/12 text-emerald">
			<BarChart3 class="h-6 w-6" />
		</div>
		<div class="flex items-center gap-2 text-sm text-ink-secondary">
			<Loader2 class="h-4 w-4 animate-spin text-emerald" />
			<span>Memverifikasi sesi Anda…</span>
		</div>
	</div>
{:else if auth.isAuthenticated}
	<AppShell>
		{@render children()}
	</AppShell>
{/if}
