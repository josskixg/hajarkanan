<script lang="ts">
	import { goto } from '$app/navigation';
	import { auth } from '$lib/auth.svelte';
	import { ApiError } from '$lib/api';
	import { onMount } from 'svelte';
	import { AlertCircle, ArrowLeft, BarChart3, Loader2 } from 'lucide-svelte';

	let displayName = $state('');
	let email = $state('');
	let password = $state('');
	let confirmPassword = $state('');
	let submitting = $state(false);
	let errorMsg = $state<string | null>(null);

	onMount(async () => {
		await auth.refresh();
		if (auth.isAuthenticated) {
			await goto('/app');
		}
	});

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = null;

		const cleanName = displayName.trim();
		const cleanEmail = email.trim();

		if (!cleanName) {
			errorMsg = 'Nama tampilan wajib diisi.';
			return;
		}
		if (!cleanEmail || !cleanEmail.includes('@')) {
			errorMsg = 'Masukkan alamat email yang valid.';
			return;
		}
		if (password.length < 8) {
			errorMsg = 'Kata sandi minimal 8 karakter.';
			return;
		}
		if (password !== confirmPassword) {
			errorMsg = 'Konfirmasi kata sandi tidak cocok.';
			return;
		}

		submitting = true;
		try {
			await auth.register(cleanEmail, password, cleanName);
			await goto('/app');
		} catch (err) {
			if (err instanceof ApiError) {
				errorMsg = err.message;
			} else {
				errorMsg = err instanceof Error ? err.message : 'Gagal mendaftar. Silakan coba lagi.';
			}
		} finally {
			submitting = false;
		}
	}
</script>

<svelte:head>
	<title>Daftar — hajarkanan</title>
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
			<h1 class="text-xl font-bold tracking-tight text-ink">Buat Akun Riset</h1>
			<p class="mt-1 text-xs text-ink-secondary">
				Daftar untuk menyimpan watchlist pribadi, menautkan bot Telegram, dan memantau skor ML harian BEI.
			</p>

			{#if errorMsg}
				<div class="mt-4 flex items-start gap-2.5 rounded-lg border border-rose/35 bg-rose/10 px-3 py-2.5 text-xs text-rose" role="alert">
					<AlertCircle class="mt-0.5 h-4 w-4 shrink-0" />
					<span>{errorMsg}</span>
				</div>
			{/if}

			<form class="mt-5 space-y-4" onsubmit={handleSubmit} novalidate>
				<div>
					<label for="reg-name" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Nama Tampilan
					</label>
					<input
						id="reg-name"
						type="text"
						autocomplete="name"
						required
						bind:value={displayName}
						placeholder="Contoh: Budi Santoso"
						class="input-field"
					/>
				</div>

				<div>
					<label for="reg-email" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Alamat Email
					</label>
					<input
						id="reg-email"
						type="email"
						autocomplete="email"
						required
						bind:value={email}
						placeholder="nama@contoh.com"
						class="input-field"
					/>
				</div>

				<div>
					<label for="reg-password" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Kata Sandi
					</label>
					<input
						id="reg-password"
						type="password"
						autocomplete="new-password"
						required
						bind:value={password}
						placeholder="Minimal 8 karakter"
						class="input-field"
					/>
				</div>

				<div>
					<label for="reg-confirm" class="mb-1.5 block text-xs font-medium text-ink-secondary">
						Konfirmasi Kata Sandi
					</label>
					<input
						id="reg-confirm"
						type="password"
						autocomplete="new-password"
						required
						bind:value={confirmPassword}
						placeholder="Ulangi kata sandi"
						class="input-field"
					/>
				</div>

				<button type="submit" disabled={submitting} class="btn-primary w-full py-2.5">
					{#if submitting}
						<Loader2 class="h-4 w-4 animate-spin" />
						<span>Mendaftarkan akun…</span>
					{:else}
						<span>Daftar &amp; Masuk</span>
					{/if}
				</button>
			</form>

			<p class="mt-5 border-t border-hairline pt-4 text-center text-xs text-ink-secondary">
				Sudah punya akun?
				<a href="/login" class="font-medium text-emerald hover:underline">Masuk di sini</a>
			</p>
		</div>
	</div>
</div>
