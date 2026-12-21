<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api';
	import type { TelegramLinkStatus, TelegramPairingCode } from '$lib/types';
	import { formatDateTimeWIB } from '$lib/format';
	import StatusPill from '$lib/components/StatusPill.svelte';
	import {
		AlertCircle,
		Bell,
		BellOff,
		Check,
		Copy,
		Loader2,
		MessageSquare,
		RefreshCw,
		Unlink
	} from 'lucide-svelte';

	let tg = $state<TelegramLinkStatus | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let pairing = $state<TelegramPairingCode | null>(null);
	let generatingCode = $state(false);
	let togglingAlerts = $state(false);
	let unlinking = $state(false);
	let copied = $state(false);
	let nowMs = $state(Date.now());

	const countdownSec = $derived.by(() => {
		if (!pairing?.expires_at) return 0;
		const exp = new Date(pairing.expires_at).getTime();
		if (Number.isNaN(exp)) return 0;
		return Math.max(0, Math.floor((exp - nowMs) / 1000));
	});

	const countdownText = $derived.by(() => {
		const mm = Math.floor(countdownSec / 60);
		const ss = countdownSec % 60;
		return `${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
	});

	async function loadTelegram() {
		loading = true;
		error = null;
		try {
			tg = await api.telegramLink();
		} catch (err) {
			error = err instanceof Error ? err.message : 'Gagal memuat status Telegram.';
		} finally {
			loading = false;
		}
	}

	async function handleGenerateCode() {
		generatingCode = true;
		error = null;
		try {
			pairing = await api.telegramPairingCode();
			nowMs = Date.now();
			copied = false;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Gagal membuat kode pairing.';
		} finally {
			generatingCode = false;
		}
	}

	async function copyPairCommand() {
		if (!pairing?.code) return;
		try {
			await navigator.clipboard.writeText(`/pair ${pairing.code}`);
			copied = true;
			window.setTimeout(() => (copied = false), 2000);
		} catch {
			// Ignore when clipboard API is blocked.
		}
	}

	async function handleToggleAlerts() {
		if (!tg) return;
		togglingAlerts = true;
		error = null;
		try {
			const res = await api.telegramPreferences(!tg.alerts_enabled);
			tg.alerts_enabled = res.alerts_enabled;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Gagal mengubah preferensi alert.';
		} finally {
			togglingAlerts = false;
		}
	}

	async function handleUnlink() {
		unlinking = true;
		error = null;
		try {
			await api.telegramUnlink();
			pairing = null;
			await loadTelegram();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Gagal memutuskan tautan Telegram.';
		} finally {
			unlinking = false;
		}
	}

	onMount(() => {
		loadTelegram();
		const id = window.setInterval(() => (nowMs = Date.now()), 1000);
		return () => window.clearInterval(id);
	});
</script>

<div class="panel p-5 space-y-4">
	<div class="flex items-start justify-between gap-3">
		<div class="flex items-center gap-2.5">
			<div class="flex h-9 w-9 items-center justify-center rounded-lg border border-sky/30 bg-sky/10 text-sky">
				<MessageSquare class="h-4.5 w-4.5" />
			</div>
			<div>
				<h2 class="text-sm font-semibold text-ink">Hubungkan Telegram</h2>
				<p class="text-[11px] text-ink-muted">Alert sinyal &amp; ringkasan harian watchlist</p>
			</div>
		</div>
		{#if tg}
			<StatusPill status={tg.linked ? 'linked' : 'disabled'} label={tg.linked ? 'Terhubung' : 'Belum Taut'} size="xs" />
		{/if}
	</div>

	{#if error}
		<div class="flex items-start gap-2 rounded-lg border border-rose/35 bg-rose/10 px-3 py-2 text-xs text-rose">
			<AlertCircle class="mt-0.5 h-3.5 w-3.5 shrink-0" />
			<span>{error}</span>
		</div>
	{/if}

	{#if loading}
		<div class="py-6 flex items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-4 w-4 animate-spin text-sky" />
			<span>Memeriksa tautan Telegram…</span>
		</div>
	{:else if tg?.linked}
		<div class="rounded-lg border border-emerald/25 bg-emerald/8 p-3.5 space-y-2 text-xs">
			<div class="flex justify-between">
				<span class="text-ink-muted">Chat ID</span>
				<span class="font-mono text-ink">{tg.chat_id_masked || '—'}</span>
			</div>
			{#if tg.username}
				<div class="flex justify-between">
					<span class="text-ink-muted">Username</span>
					<span class="font-mono text-ink">@{tg.username.replace(/^@/, '')}</span>
				</div>
			{/if}
			<div class="flex justify-between">
				<span class="text-ink-muted">Terhubung sejak</span>
				<span class="font-num text-ink-secondary">{formatDateTimeWIB(tg.linked_at)}</span>
			</div>
		</div>

		<div class="flex items-center justify-between rounded-lg border border-hairline bg-canvas/60 px-3.5 py-3">
			<div class="flex items-center gap-2.5">
				{#if tg.alerts_enabled}
					<Bell class="h-4 w-4 text-emerald" />
				{:else}
					<BellOff class="h-4 w-4 text-ink-muted" />
				{/if}
				<div>
					<div class="text-xs font-medium text-ink">Notifikasi Harian</div>
					<div class="text-[11px] text-ink-muted">
						{tg.alerts_enabled ? 'Aktif — dikirim sesuai jadwal WIB' : 'Dijeda sementara'}
					</div>
				</div>
			</div>
			<button
				type="button"
				role="switch"
				aria-checked={tg.alerts_enabled}
				aria-label="Toggle alert harian Telegram"
				disabled={togglingAlerts}
				onclick={handleToggleAlerts}
				class="relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors {tg.alerts_enabled
					? 'border-emerald/50 bg-emerald/30'
					: 'border-hairline-strong bg-surface-elevated'}"
			>
				<span
					class="inline-block h-4 w-4 transform rounded-full bg-ink transition-transform {tg.alerts_enabled
						? 'translate-x-5.5 bg-emerald'
						: 'translate-x-1 bg-ink-muted'}"
				></span>
			</button>
		</div>

		<button type="button" onclick={handleUnlink} disabled={unlinking} class="btn-danger w-full">
			{#if unlinking}
				<Loader2 class="h-3.5 w-3.5 animate-spin" />
			{:else}
				<Unlink class="h-3.5 w-3.5" />
			{/if}
			<span>Putuskan Tautan Telegram</span>
		</button>
	{:else}
		<p class="text-xs leading-relaxed text-ink-secondary">
			Buat kode pairing sekali pakai, lalu kirim perintah tersebut ke bot Telegram
			{#if tg?.bot_username}
				<strong class="font-mono text-ink">@{tg.bot_username.replace(/^@/, '')}</strong>
			{:else}
				resmi server ini
			{/if}
			untuk menghubungkan akun Anda.
		</p>

		{#if pairing}
			<div class="rounded-lg border border-sky/35 bg-sky/8 p-4 space-y-3">
				<div class="flex items-center justify-between text-[11px]">
					<span class="text-sky font-medium">Kode Pairing Sekali Pakai</span>
					<span class="font-num {countdownSec > 0 ? 'text-ink-secondary' : 'text-rose'}">
						{countdownSec > 0 ? `Berlaku ${countdownText}` : 'Kedaluwarsa'}
					</span>
				</div>

				<div class="flex items-center justify-between gap-2 rounded-md border border-hairline-strong bg-canvas px-3 py-2.5">
					<code class="font-mono text-base font-bold tracking-wider text-ink">/pair {pairing.code}</code>
					<button
						type="button"
						onclick={copyPairCommand}
						class="inline-flex items-center gap-1 rounded border border-hairline-strong bg-surface-elevated px-2 py-1 text-[11px] font-medium text-ink hover:bg-surface-hover"
					>
						{#if copied}
							<Check class="h-3.5 w-3.5 text-emerald" />
							<span class="text-emerald">Disalin</span>
						{:else}
							<Copy class="h-3.5 w-3.5" />
							<span>Salin</span>
						{/if}
					</button>
				</div>

				<ol class="list-decimal list-inside space-y-1 text-[11px] text-ink-secondary">
					<li>Buka Telegram dan cari <span class="font-mono text-ink">{pairing.bot_username ? `@${pairing.bot_username.replace(/^@/, '')}` : 'bot hajarkanan'}</span>.</li>
					<li>Kirim perintah <code class="font-mono text-ink">/pair {pairing.code}</code>.</li>
					<li>Klik <strong>Periksa Status</strong> di bawah setelah bot mengonfirmasi.</li>
				</ol>
			</div>
		{/if}

		<div class="flex flex-wrap gap-2">
			<button type="button" onclick={handleGenerateCode} disabled={generatingCode} class="btn-primary flex-1 text-xs">
				{#if generatingCode}<Loader2 class="h-3.5 w-3.5 animate-spin" />{/if}
				<span>{pairing ? 'Buat Kode Baru' : 'Buat Kode Pairing'}</span>
			</button>
			<button type="button" onclick={loadTelegram} disabled={loading} class="btn-secondary text-xs">
				<RefreshCw class="h-3.5 w-3.5" />
				<span>Periksa Status</span>
			</button>
		</div>
	{/if}
</div>
