<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api';
	import type { WatchlistItem } from '$lib/types';
	import WatchlistPanel from '$lib/components/watchlist/WatchlistPanel.svelte';
	import TelegramPairingCard from '$lib/components/watchlist/TelegramPairingCard.svelte';

	let items = $state<WatchlistItem[]>([]);
	let wlLoading = $state(true);
	let wlError = $state<string | null>(null);
	let adding = $state(false);
	let addError = $state<string | null>(null);
	let removingSymbol = $state<string | null>(null);

	async function loadWatchlist() {
		wlLoading = true;
		wlError = null;
		try {
			const res = await api.watchlist();
			items = res.items ?? [];
		} catch (err) {
			wlError = err instanceof Error ? err.message : 'Gagal memuat watchlist.';
		} finally {
			wlLoading = false;
		}
	}

	async function handleAdd(sym: string, notes: string): Promise<boolean> {
		adding = true;
		addError = null;
		try {
			await api.addWatchlist(sym, notes);
			await loadWatchlist();
			return true;
		} catch (err) {
			addError = err instanceof ApiError ? err.message : 'Gagal menambahkan emiten.';
			return false;
		} finally {
			adding = false;
		}
	}

	async function handleRemove(sym: string) {
		removingSymbol = sym;
		try {
			await api.removeWatchlist(sym);
			items = items.filter((item) => item.symbol !== sym);
		} catch (err) {
			wlError = err instanceof ApiError ? err.message : `Gagal menghapus ${sym}.`;
		} finally {
			removingSymbol = null;
		}
	}

	onMount(loadWatchlist);
</script>

<svelte:head>
	<title>Watchlist &amp; Telegram — hajarkanan</title>
</svelte:head>

<div class="space-y-5">
	<div>
		<h1 class="text-2xl font-bold tracking-tight text-ink">Watchlist Pribadi &amp; Telegram</h1>
		<p class="mt-1 text-xs text-ink-secondary">
			Kelola daftar emiten pantauan Anda dan tautkan akun ke bot Telegram untuk menerima ringkasan harian.
		</p>
	</div>

	<div class="grid gap-5 lg:grid-cols-12">
		<div class="lg:col-span-7">
			<WatchlistPanel
				{items}
				loading={wlLoading}
				error={wlError}
				{adding}
				{addError}
				{removingSymbol}
				onReload={loadWatchlist}
				onAdd={handleAdd}
				onRemove={handleRemove}
			/>
		</div>
		<div class="lg:col-span-5">
			<TelegramPairingCard />
		</div>
	</div>
</div>
