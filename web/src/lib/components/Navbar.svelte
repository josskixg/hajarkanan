<script lang="ts">
	import { auth } from '$lib/auth.svelte';
	import { ArrowRight, BarChart3, Menu, X } from 'lucide-svelte';

	let mobileOpen = $state(false);
</script>

<header class="sticky top-0 z-40 border-b border-hairline bg-canvas/88 backdrop-blur-md">
	<div class="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
		<a href="/" class="flex items-center gap-2.5 text-ink no-underline group">
			<div
				class="flex h-8 w-8 items-center justify-center rounded-lg border border-emerald/35 bg-emerald/12 text-emerald transition-colors group-hover:bg-emerald/20"
			>
				<BarChart3 class="h-4.5 w-4.5" />
			</div>
			<div class="flex flex-col leading-none">
				<span class="font-mono text-sm font-bold tracking-tight text-ink">hajarkanan</span>
				<span class="mt-0.5 text-[10px] font-medium tracking-wider text-ink-muted uppercase">
					BEI Quant Terminal
				</span>
			</div>
		</a>

		<nav class="hidden items-center gap-6 md:flex">
			<a href="/#ringkasan" class="text-sm text-ink-secondary transition-colors hover:text-ink">
				Ringkasan
			</a>
			<a href="/#arsitektur" class="text-sm text-ink-secondary transition-colors hover:text-ink">
				Arsitektur
			</a>
			<a href="/#metodologi" class="text-sm text-ink-secondary transition-colors hover:text-ink">
				Metodologi
			</a>
			<a href="/#fitur" class="text-sm text-ink-secondary transition-colors hover:text-ink">
				Fitur
			</a>
		</nav>

		<div class="hidden items-center gap-2.5 md:flex">
			{#if auth.isAuthenticated}
				<a href="/app" class="btn-primary">
					<span>Buka Dashboard</span>
					<ArrowRight class="h-4 w-4" />
				</a>
			{:else}
				<a href="/login" class="btn-secondary">Masuk</a>
				<a href="/register" class="btn-primary">
					<span>Daftar</span>
					<ArrowRight class="h-4 w-4" />
				</a>
			{/if}
		</div>

		<button
			type="button"
			class="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-hairline bg-surface text-ink-secondary hover:text-ink md:hidden"
			onclick={() => (mobileOpen = !mobileOpen)}
			aria-label={mobileOpen ? 'Tutup menu' : 'Buka menu'}
		>
			{#if mobileOpen}
				<X class="h-4.5 w-4.5" />
			{:else}
				<Menu class="h-4.5 w-4.5" />
			{/if}
		</button>
	</div>

	{#if mobileOpen}
		<div class="border-t border-hairline bg-surface px-4 py-4 md:hidden">
			<nav class="flex flex-col gap-3">
				<a
					href="/#ringkasan"
					class="text-sm text-ink-secondary hover:text-ink"
					onclick={() => (mobileOpen = false)}
				>
					Ringkasan
				</a>
				<a
					href="/#arsitektur"
					class="text-sm text-ink-secondary hover:text-ink"
					onclick={() => (mobileOpen = false)}
				>
					Arsitektur
				</a>
				<a
					href="/#metodologi"
					class="text-sm text-ink-secondary hover:text-ink"
					onclick={() => (mobileOpen = false)}
				>
					Metodologi
				</a>
				<a
					href="/#fitur"
					class="text-sm text-ink-secondary hover:text-ink"
					onclick={() => (mobileOpen = false)}
				>
					Fitur
				</a>
				<div class="mt-2 flex flex-col gap-2 border-t border-hairline pt-3">
					{#if auth.isAuthenticated}
						<a href="/app" class="btn-primary w-full" onclick={() => (mobileOpen = false)}>
							<span>Buka Dashboard</span>
							<ArrowRight class="h-4 w-4" />
						</a>
					{:else}
						<a href="/login" class="btn-secondary w-full" onclick={() => (mobileOpen = false)}>
							Masuk
						</a>
						<a href="/register" class="btn-primary w-full" onclick={() => (mobileOpen = false)}>
							Daftar
						</a>
					{/if}
				</div>
			</nav>
		</div>
	{/if}
</header>
