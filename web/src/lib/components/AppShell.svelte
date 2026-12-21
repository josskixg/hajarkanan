<script lang="ts">
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import type { HealthResponse } from '$lib/types';
	import StatusPill from './StatusPill.svelte';
	import {
		Activity,
		BarChart3,
		Bookmark,
		Cpu,
		ExternalLink,
		LogOut,
		Menu,
		Search,
		Shield,
		X
	} from 'lucide-svelte';

	interface Props {
		children: Snippet;
	}

	let { children }: Props = $props();

	let mobileOpen = $state(false);
	let health = $state<HealthResponse | null>(null);
	let healthError = $state(false);

	const navItems = [
		{ href: '/app', label: 'Screener Harian', desc: 'Skor ML & filter likuid', icon: Search, exact: true },
		{ href: '/app/models', label: 'Model & Uji Balik', desc: 'Leaderboard & kurva ekuitas', icon: Cpu, exact: false },
		{ href: '/app/watchlist', label: 'Watchlist & Telegram', desc: 'Pantauan & notifikasi', icon: Bookmark, exact: false },
		{ href: '/app/status', label: 'Status Sistem', desc: 'Pipeline, data & ONNX', icon: Activity, exact: false }
	];

	function isActive(href: string, exact: boolean): boolean {
		const path = page.url.pathname;
		if (exact) return path === href || path.startsWith('/app/stocks/');
		return path === href || path.startsWith(`${href}/`);
	}

	async function fetchHealth() {
		try {
			health = await api.health();
			healthError = false;
		} catch {
			health = null;
			healthError = true;
		}
	}

	async function handleLogout() {
		await auth.logout();
		await goto('/login');
	}

	onMount(() => {
		fetchHealth();
		const id = window.setInterval(fetchHealth, 60000);
		return () => window.clearInterval(id);
	});
</script>

<div class="min-h-dvh bg-canvas text-ink flex flex-col lg:flex-row">
	<!-- Desktop Sidebar -->
	<aside
		class="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:border-r lg:border-hairline lg:bg-surface/80 lg:sticky lg:top-0 lg:h-dvh"
	>
		<div class="flex h-16 items-center justify-between border-b border-hairline px-5">
			<a href="/app" class="flex items-center gap-2.5 text-ink no-underline">
				<div
					class="flex h-8 w-8 items-center justify-center rounded-lg border border-emerald/35 bg-emerald/12 text-emerald"
				>
					<BarChart3 class="h-4 w-4" />
				</div>
				<div class="flex flex-col leading-none">
					<span class="font-mono text-sm font-bold tracking-tight">hajarkanan</span>
					<span class="mt-0.5 text-[10px] font-medium tracking-wider text-ink-muted uppercase">
						Terminal Riset BEI
					</span>
				</div>
			</a>
		</div>

		<nav class="flex-1 overflow-y-auto px-3 py-4 space-y-1">
			{#each navItems as item (item.href)}
				{@const active = isActive(item.href, item.exact)}
				{@const Icon = item.icon}
				<a
					href={item.href}
					class="flex items-start gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors {active
						? 'bg-emerald/12 text-emerald border border-emerald/25'
						: 'text-ink-secondary border border-transparent hover:bg-surface-elevated hover:text-ink'}"
				>
					<Icon class="mt-0.5 h-4 w-4 shrink-0" />
					<div class="min-w-0 leading-tight">
						<div class="font-medium truncate">{item.label}</div>
						<div class="mt-0.5 text-[11px] {active ? 'text-emerald/80' : 'text-ink-muted'} truncate">
							{item.desc}
						</div>
					</div>
				</a>
			{/each}

			<div class="pt-4 mt-4 border-t border-hairline px-1">
				<a
					href="/"
					class="flex items-center justify-between rounded-lg px-2.5 py-2 text-xs text-ink-muted hover:bg-surface-elevated hover:text-ink transition-colors"
				>
					<span>Halaman Publik</span>
					<ExternalLink class="h-3.5 w-3.5" />
				</a>
			</div>
		</nav>

		<!-- Live Health & User Footer -->
		<div class="border-t border-hairline p-3 space-y-3">
			<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2 space-y-1.5">
				<div class="flex items-center justify-between text-[11px]">
					<span class="text-ink-muted">API Backend</span>
					{#if healthError}
						<StatusPill status="offline" label="Terputus" size="xs" />
					{:else if health}
						<StatusPill status={health.status} label={health.status === 'ok' ? 'Terhubung' : health.status} size="xs" />
					{:else}
						<span class="text-ink-muted text-[11px]">Memeriksa…</span>
					{/if}
				</div>
				{#if health}
					<div class="flex items-center justify-between text-[11px]">
						<span class="text-ink-muted">ONNX</span>
						<StatusPill status={health.onnx_status} size="xs" />
					</div>
					<div class="flex items-center justify-between text-[10px] text-ink-muted font-num pt-0.5">
						<span>Waktu</span>
						<span class="truncate max-w-[140px]">{health.time_wib}</span>
					</div>
				{/if}
			</div>

			{#if auth.user}
				<div class="flex items-center justify-between gap-2 px-1">
					<div class="min-w-0">
						<div class="flex items-center gap-1.5">
							<span class="truncate text-xs font-semibold text-ink">
								{auth.user.display_name || auth.user.email}
							</span>
							{#if auth.isAdmin}
								<span
									class="inline-flex items-center gap-0.5 rounded border border-amber/35 bg-amber/12 px-1.5 py-0.5 text-[9px] font-semibold text-amber uppercase"
								>
									<Shield class="h-2.5 w-2.5" />
									Admin
								</span>
							{/if}
						</div>
						<div class="truncate text-[11px] text-ink-muted">{auth.user.email}</div>
					</div>
					<button
						type="button"
						onclick={handleLogout}
						title="Keluar"
						class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-hairline bg-surface-elevated text-ink-secondary hover:border-rose/40 hover:text-rose transition-colors"
					>
						<LogOut class="h-3.5 w-3.5" />
					</button>
				</div>
			{/if}
		</div>
	</aside>

	<!-- Mobile Top Header -->
	<header class="sticky top-0 z-40 flex h-14 items-center justify-between border-b border-hairline bg-surface/95 px-4 backdrop-blur-md lg:hidden">
		<a href="/app" class="flex items-center gap-2 text-ink no-underline">
			<div class="flex h-7 w-7 items-center justify-center rounded-md border border-emerald/35 bg-emerald/12 text-emerald">
				<BarChart3 class="h-4 w-4" />
			</div>
			<span class="font-mono text-sm font-bold tracking-tight">hajarkanan</span>
		</a>
		<div class="flex items-center gap-2">
			{#if healthError}
				<StatusPill status="offline" label="API" size="xs" />
			{:else if health}
				<StatusPill status={health.status} label="API" size="xs" />
			{/if}
			<button
				type="button"
				onclick={() => (mobileOpen = !mobileOpen)}
				class="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-hairline bg-canvas text-ink-secondary"
				aria-label="Menu navigasi"
			>
				{#if mobileOpen}
					<X class="h-4.5 w-4.5" />
				{:else}
					<Menu class="h-4.5 w-4.5" />
				{/if}
			</button>
		</div>
	</header>

	<!-- Mobile Drawer -->
	{#if mobileOpen}
		<div class="fixed inset-0 z-50 lg:hidden">
			<button
				type="button"
				class="absolute inset-0 bg-black/60 backdrop-blur-xs"
				aria-label="Tutup navigasi"
				onclick={() => (mobileOpen = false)}
			></button>
			<div class="relative flex h-full w-72 max-w-[85vw] flex-col border-r border-hairline bg-surface">
				<div class="flex h-14 items-center justify-between border-b border-hairline px-4">
					<span class="font-mono text-sm font-bold">hajarkanan</span>
					<button
						type="button"
						onclick={() => (mobileOpen = false)}
						class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-hairline text-ink-secondary"
						aria-label="Tutup menu"
					>
						<X class="h-4 w-4" />
					</button>
				</div>
				<nav class="flex-1 overflow-y-auto px-3 py-4 space-y-1">
					{#each navItems as item (item.href)}
						{@const active = isActive(item.href, item.exact)}
						{@const Icon = item.icon}
						<a
							href={item.href}
							onclick={() => (mobileOpen = false)}
							class="flex items-start gap-3 rounded-lg px-3 py-2.5 text-sm {active
								? 'bg-emerald/12 text-emerald border border-emerald/25'
								: 'text-ink-secondary border border-transparent hover:bg-surface-elevated hover:text-ink'}"
						>
							<Icon class="mt-0.5 h-4 w-4 shrink-0" />
							<div class="leading-tight">
								<div class="font-medium">{item.label}</div>
								<div class="mt-0.5 text-[11px] text-ink-muted">{item.desc}</div>
							</div>
						</a>
					{/each}
					<div class="pt-3 mt-3 border-t border-hairline">
						<a
							href="/"
							onclick={() => (mobileOpen = false)}
							class="flex items-center justify-between rounded-lg px-3 py-2 text-xs text-ink-muted hover:text-ink"
						>
							<span>Halaman Publik</span>
							<ExternalLink class="h-3.5 w-3.5" />
						</a>
					</div>
				</nav>
				{#if auth.user}
					<div class="border-t border-hairline p-4 space-y-3">
						<div>
							<div class="flex items-center gap-1.5">
								<span class="text-xs font-semibold text-ink">{auth.user.display_name || auth.user.email}</span>
								{#if auth.isAdmin}
									<span class="rounded border border-amber/35 bg-amber/12 px-1.5 py-0.5 text-[9px] font-semibold text-amber uppercase">
										Admin
									</span>
								{/if}
							</div>
							<div class="text-[11px] text-ink-muted truncate">{auth.user.email}</div>
						</div>
						<button type="button" onclick={handleLogout} class="btn-danger w-full">
							<LogOut class="h-3.5 w-3.5" />
							<span>Keluar</span>
						</button>
					</div>
				{/if}
			</div>
		</div>
	{/if}

	<!-- Main Content -->
	<main class="flex-1 min-w-0">
		<div class="mx-auto max-w-[1440px] px-4 py-5 sm:px-6 lg:px-8 lg:py-6">
			{@render children()}
		</div>
	</main>
</div>
