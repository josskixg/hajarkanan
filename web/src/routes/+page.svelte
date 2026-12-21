<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import type { PublicOverview } from '$lib/types';
	import Navbar from '$lib/components/Navbar.svelte';
	import LandingHero from '$lib/components/landing/LandingHero.svelte';
	import LandingOverview from '$lib/components/landing/LandingOverview.svelte';
	import LandingSections from '$lib/components/landing/LandingSections.svelte';

	let overview = $state<PublicOverview | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);

	async function loadOverview() {
		loading = true;
		error = null;
		try {
			overview = await api.publicOverview();
		} catch (err) {
			error = err instanceof Error ? err.message : 'Gagal memuat ringkasan publik.';
			overview = null;
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		auth.refresh();
		loadOverview();
	});
</script>

<svelte:head>
	<title>hajarkanan — Terminal Riset &amp; ML Saham BEI</title>
</svelte:head>

<div class="min-h-dvh bg-canvas text-ink flex flex-col">
	<Navbar />

	<main class="flex-1">
		<LandingHero {overview} {loading} {error} onRetry={loadOverview} />
		<LandingOverview {overview} {loading} {error} />
		<LandingSections />
	</main>

	<footer class="border-t border-hairline bg-surface/60">
		<div class="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-6 text-xs text-ink-muted sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
			<div>
				<span class="font-mono font-semibold text-ink-secondary">hajarkanan</span> — Platform riset kuantitatif &amp; dataset saham BEI.
			</div>
			<div>Bukan nasihat keuangan atau ajakan transaksi efek.</div>
		</div>
	</footer>
</div>
