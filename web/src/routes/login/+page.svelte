<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import { ApiError } from '$lib/api';
	import { onMount } from 'svelte';
	import { AlertCircle, ArrowLeft, BarChart3, Loader2 } from 'lucide-svelte';

	let email = $state('');
	let password = $state('');
	let submitting = $state(false);
	let errorMsg = $state<string | null>(null);

	const nextPath = $derived.by(() => {
		const raw = page.url.searchParams.get('next');
		if (raw && raw.startsWith('/') && !raw.startsWith('//')) return raw;
		return '/app';
	});

	onMount(async () => {
		await auth.refresh();
		if (auth.isAuthenticated) {
			await goto(nextPath);
		}
	});

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = null;
		const cleanEmail = email.trim();
		if (!cleanEmail || !password) {
			errorMsg = 'Email dan kata sandi wajib diisi.';
			return;
		}
		submitting = true;
		try {
			await auth.login(cleanEmail, password);
			await goto(nextPath);
		} catch (err) {
			if (err instanceof ApiError) {
				errorMsg = err.message;
			} else {
				errorMsg = err instanceof Error ? err.message : 'Gagal masuk. Silakan coba lagi.';
			}
		} finally {
			submitting = false;
		}
	}
</script>

<svelte:head>
	<title>Masuk — hajarkanan</title>
</svelte:head>

<div class="min-h-dvh bg-canvas bg-terminal-grid flex flex-col items-center justify-center px-4 py-10">
	<div class="w-full max-w-md">
		<div class="mb-6 flex items-center justify-between">
			<a href="/" class="inline-flex items-center gap-1.5 text-xs text-ink-secondary hover:text-ink transition-colors">
				<ArrowLeft class="h-3.5 w-3.5" />
				<span>Kembali ke beranda</span>
			</a>
			<a href="/" class="inline-flex items-center gap-2 text-ink no-underline">
				<div class="flex h-7 w-7 items-center justify-center rounded-md border border-emerald/35 bg-emerald/12 text-emerald">
					<BarChart3 class="h-4 w-4" />
				</div>
				<span class="font-mono text-sm font-bold tracking-tight">hajarkanan</span>
			</a>
		</div>

		<div class="panel p-6 sm:p-7 shadow-2xl">
			<h1 class="text-xl font-bold tracking-tight text-ink">Masuk ke Terminal</h1>
			<p class="mt-1 text-xs text-ink-secondary">
				Gunakan akun Anda untuk mengakses screener ML, grafik saham, uji balik model, dan alert Telegram.
			</p>

			{#if errorMsg}
				<div class="mt-4 flex items-start gap-2.5 rounded-lg border border-rose/35 bg-rose/10 px-3 py-2.5 text-xs text-rose" role="alert">
					<AlertCircle class="mt-0.5 h-4 w-4 shrink-0" />
					<span>{errorMsg}</span>
				</div>
			{/if}

			<form class="mt-5 space-y-4" onsubmit={handleSubmit} novalidate>
				<div>
					<label for="login-email" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Alamat Email
					</label>
					<input
						id="login-email"
						type="email"
						autocomplete="email"
						required
						bind:value={email}
						placeholder="nama@contoh.com"
						class="input-field"
					/>
				</div>

				<div>
					<label for="login-password" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Kata Sandi
					</label>
					<input
						id="login-password"
						type="password"
						autocomplete="current-password"
						required
						bind:value={password}
						placeholder="Masukkan kata sandi"
						class="input-field"
					/>
				</div>

				<button type="submit" disabled={submitting} class="btn-primary w-full py-2.5">
					{#if submitting}
						<Loader2 class="h-4 w-4 animate-spin" />
						<span>Memverifikasi…</span>
					{:else}
						<span>Masuk</span>
					{/if}
				</button>
			</form>

			<p class="mt-5 border-t border-hairline pt-4 text-center text-xs text-ink-secondary">
				Belum memiliki akun?
				<a href="/register" class="font-medium text-emerald hover:underline">Daftar sekarang</a>
			</p>
		</div>
	</div>
</div>
