<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import type { SystemStatusResponse } from '$lib/types';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PipelineStatusCard from '$lib/components/status/PipelineStatusCard.svelte';
	import RuntimeStatusGrid from '$lib/components/status/RuntimeStatusGrid.svelte';
	import { Loader2, Play, RefreshCw, RotateCw, Shield } from 'lucide-svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let status = $state<SystemStatusResponse | null>(null);

	let runningPipeline = $state(false);
	let reloadingModels = $state(false);
	let adminNotice = $state<{ tone: 'ok' | 'err'; text: string } | null>(null);

	async function loadStatus() {
		loading = true;
		error = null;
		try {
			status = await api.status();
		} catch (err) {
			error = err instanceof Error ? err.message : 'Gagal memuat status sistem.';
			status = null;
		} finally {
			loading = false;
		}
	}

	async function triggerPipelineRun() {
		runningPipeline = true;
		adminNotice = null;
		try {
			const res = await api.adminRunPipeline();
			adminNotice = {
				tone: 'ok',
				text: res.started
					? `Update harian berhasil dijadwalkan${res.job?.id ? ` (Job ID: ${res.job.id})` : ''}.`
					: 'Permintaan update harian diterima server.'
			};
			await loadStatus();
		} catch (err) {
			adminNotice = {
				tone: 'err',
				text: err instanceof ApiError ? err.message : 'Gagal menjalankan update harian.'
			};
		} finally {
			runningPipeline = false;
		}
	}

	async function triggerReloadModels() {
		reloadingModels = true;
		adminNotice = null;
		try {
			const res = await api.adminReloadModels();
			adminNotice = {
				tone: res.reloaded ? 'ok' : 'err',
				text: res.reloaded
					? `Model ONNX dimuat ulang (status: ${res.onnx?.status ?? 'unknown'}).`
					: 'Gagal memuat ulang model ONNX.'
			};
			await loadStatus();
		} catch (err) {
			adminNotice = {
				tone: 'err',
				text: err instanceof ApiError ? err.message : 'Gagal memuat ulang model ONNX.'
			};
		} finally {
			reloadingModels = false;
		}
	}

	onMount(loadStatus);
</script>

<svelte:head>
	<title>Status Sistem — hajarkanan</title>
</svelte:head>

<div class="space-y-5">
	<div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
		<div>
			<h1 class="text-2xl font-bold tracking-tight text-ink">Status Pipeline, Dataset &amp; ONNX</h1>
			<p class="mt-1 text-xs text-ink-secondary">
				Telemetri ketersediaan data EOD, kesehatan sumber IDX/Yahoo, status runtime ONNX, scheduler, dan bot Telegram.
			</p>
		</div>
		<button type="button" class="btn-secondary py-1.5 text-xs" onclick={loadStatus} disabled={loading}>
			<RefreshCw class="h-3.5 w-3.5 {loading ? 'animate-spin' : ''}" />
			<span>Segarkan</span>
		</button>
	</div>

	{#if adminNotice}
		<div
			class="rounded-lg border px-4 py-2.5 text-xs font-medium {adminNotice.tone === 'ok'
				? 'border-emerald/35 bg-emerald/10 text-emerald'
				: 'border-rose/35 bg-rose/10 text-rose'}"
			role="status"
		>
			{adminNotice.text}
		</div>
	{/if}

	{#if auth.isAdmin}
		<div class="panel border-amber/30 bg-amber/5 p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
			<div class="flex items-start gap-2.5">
				<Shield class="mt-0.5 h-4 w-4 shrink-0 text-amber" />
				<div>
					<h2 class="text-xs font-semibold text-amber uppercase tracking-wide">Kontrol Administrator</h2>
					<p class="mt-0.5 text-[11px] text-ink-secondary">
						Picu pembaruan pipeline harian Python atau muat ulang artefak ONNX di backend Go.
					</p>
				</div>
			</div>
			<div class="flex flex-wrap gap-2">
				<button type="button" class="btn-primary text-xs" onclick={triggerPipelineRun} disabled={runningPipeline}>
					{#if runningPipeline}<Loader2 class="h-3.5 w-3.5 animate-spin" />{:else}<Play class="h-3.5 w-3.5" />{/if}
					<span>Jalankan Update Harian</span>
				</button>
				<button type="button" class="btn-secondary text-xs" onclick={triggerReloadModels} disabled={reloadingModels}>
					{#if reloadingModels}<Loader2 class="h-3.5 w-3.5 animate-spin" />{:else}<RotateCw class="h-3.5 w-3.5" />{/if}
					<span>Muat Ulang Model ONNX</span>
				</button>
			</div>
		</div>
	{/if}

	{#if error}
		<EmptyState variant="error" title="Gagal memuat status sistem" description={error} onRetry={loadStatus} />
	{:else if loading && !status}
		<div class="panel p-12 flex flex-col items-center justify-center gap-2 text-xs text-ink-secondary">
			<Loader2 class="h-5 w-5 animate-spin text-emerald" />
			<span>Memuat telemetri sistem…</span>
		</div>
	{:else}
		<PipelineStatusCard pipeline={status?.pipeline ?? null} />
		<RuntimeStatusGrid
			onnx={status?.onnx ?? null}
			scheduler={status?.scheduler ?? null}
			telegram={status?.telegram ?? null}
		/>
	{/if}
</div>
