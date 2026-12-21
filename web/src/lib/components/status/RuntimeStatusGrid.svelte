<script lang="ts">
	import type { OnnxStatus, SchedulerStatus, TelegramSystemStatus } from '$lib/types';
	import { formatDateTimeWIB, formatNumber } from '$lib/format';
	import StatusPill from '$lib/components/StatusPill.svelte';
	import { Clock, Cpu, MessageSquare } from 'lucide-svelte';

	interface Props {
		onnx: OnnxStatus | null;
		scheduler: SchedulerStatus | null;
		telegram: TelegramSystemStatus | null;
	}

	let { onnx, scheduler, telegram }: Props = $props();

	const onnxModels = $derived(onnx?.models ?? []);
</script>

<div class="grid gap-5 lg:grid-cols-12">
	<div class="panel p-5 space-y-3 lg:col-span-7">
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div class="flex items-center gap-2">
				<Cpu class="h-4.5 w-4.5 text-emerald" />
				<h2 class="text-sm font-semibold text-ink">Runtime ONNX &amp; Validasi Parity</h2>
			</div>
			<StatusPill status={onnx?.status ?? 'unavailable'} size="xs" />
		</div>

		{#if onnx}
			<dl class="grid grid-cols-2 gap-3 text-xs">
				<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
					<dt class="text-[10.5px] text-ink-muted">Model Dimuat</dt>
					<dd class="mt-0.5 font-num font-semibold text-ink">
						{formatNumber(onnx.loaded_count ?? onnxModels.length, 0)}
					</dd>
				</div>
				<div class="rounded-lg border border-hairline bg-canvas/60 px-3 py-2">
					<dt class="text-[10.5px] text-ink-muted">Golden Parity Check</dt>
					<dd class="mt-0.5 font-medium {onnx.parity_ok === true ? 'text-emerald' : onnx.parity_ok === false ? 'text-rose' : 'text-ink-muted'}">
						{onnx.parity_ok === true ? 'Lolos' : onnx.parity_ok === false ? 'Gagal Parity' : 'Belum Dicek'}
					</dd>
				</div>
			</dl>

			{#if onnx.detail || onnx.error}
				<div
					class="rounded-lg border px-3 py-2 text-xs {onnx.error
						? 'border-rose/30 bg-rose/8 text-rose'
						: 'border-hairline bg-canvas/60 text-ink-secondary'}"
				>
					{onnx.error || onnx.detail}
				</div>
			{/if}

			{#if onnxModels.length > 0}
				<div class="overflow-x-auto rounded-lg border border-hairline">
					<table class="w-full text-left text-[11px]">
						<thead class="border-b border-hairline bg-surface-elevated/60 text-[10px] text-ink-muted uppercase">
							<tr>
								<th class="px-3 py-2 font-medium">ID Model</th>
								<th class="px-3 py-2 font-medium">Status</th>
								<th class="px-3 py-2 font-medium">Parity</th>
								<th class="px-3 py-2 text-right font-medium">Max Diff</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-hairline">
							{#each onnxModels as m (m.id)}
								<tr>
									<td class="px-3 py-2 font-mono text-ink">{m.id}</td>
									<td class="px-3 py-2">
										<StatusPill status={m.loaded === false ? 'error' : 'ready'} label={m.loaded === false ? 'Gagal' : 'Dimuat'} size="xs" />
									</td>
									<td class="px-3 py-2">
										{#if m.parity_ok === true}
											<span class="text-emerald font-medium">OK</span>
										{:else if m.parity_ok === false}
											<span class="text-rose font-medium">Mismatch</span>
										{:else}
											<span class="text-ink-muted">—</span>
										{/if}
									</td>
									<td class="px-3 py-2 text-right font-num text-ink-secondary">
										{typeof m.max_abs_diff === 'number' ? m.max_abs_diff.toExponential(2) : '—'}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		{:else}
			<p class="text-xs text-ink-muted">Status ONNX belum dilaporkan oleh backend.</p>
		{/if}
	</div>

	<div class="space-y-5 lg:col-span-5">
		<div class="panel p-5 space-y-3">
			<div class="flex items-center justify-between">
				<div class="flex items-center gap-2">
					<Clock class="h-4 w-4 text-sky" />
					<h2 class="text-sm font-semibold text-ink">Scheduler Harian (WIB)</h2>
				</div>
				<StatusPill status={scheduler?.enabled ? 'enabled' : 'disabled'} label={scheduler?.enabled ? 'Aktif' : 'Nonaktif'} size="xs" />
			</div>
			{#if scheduler}
				<dl class="space-y-1.5 text-xs">
					<div class="flex justify-between">
						<dt class="text-ink-muted">Jadwal</dt>
						<dd class="font-num text-ink">{scheduler.time_wib || '—'} WIB (Sen–Jum)</dd>
					</div>
					<div class="flex justify-between">
						<dt class="text-ink-muted">Status Jalan</dt>
						<dd class="text-ink-secondary">{scheduler.running ? 'Sedang berjalan' : scheduler.last_status || 'Idle'}</dd>
					</div>
					<div class="flex justify-between">
						<dt class="text-ink-muted">Eksekusi Terakhir</dt>
						<dd class="font-num text-ink-secondary">{formatDateTimeWIB(scheduler.last_run_at)}</dd>
					</div>
				</dl>
				{#if scheduler.last_error}
					<p class="rounded border border-rose/30 bg-rose/8 px-2.5 py-1.5 text-[11px] text-rose">{scheduler.last_error}</p>
				{/if}
			{:else}
				<p class="text-xs text-ink-muted">Telemetri scheduler tidak tersedia.</p>
			{/if}
		</div>

		<div class="panel p-5 space-y-3">
			<div class="flex items-center justify-between">
				<div class="flex items-center gap-2">
					<MessageSquare class="h-4 w-4 text-sky" />
					<h2 class="text-sm font-semibold text-ink">Bot Telegram</h2>
				</div>
				<StatusPill
					status={telegram?.running ? 'ok' : telegram?.configured ? 'warning' : 'disabled'}
					label={telegram?.running ? 'Berjalan' : telegram?.configured ? 'Terkonfigurasi' : 'Nonaktif'}
					size="xs"
				/>
			</div>
			{#if telegram}
				<dl class="space-y-1.5 text-xs">
					<div class="flex justify-between">
						<dt class="text-ink-muted">Username Bot</dt>
						<dd class="font-mono text-ink">{telegram.bot_username ? `@${telegram.bot_username.replace(/^@/, '')}` : '—'}</dd>
					</div>
					<div class="flex justify-between">
						<dt class="text-ink-muted">Pengguna Terhubung</dt>
						<dd class="font-num text-ink-secondary">{formatNumber(telegram.linked_users_count, 0)}</dd>
					</div>
				</dl>
				{#if telegram.detail}
					<p class="text-[11px] text-ink-muted">{telegram.detail}</p>
				{/if}
			{:else}
				<p class="text-xs text-ink-muted">Telemetri bot Telegram tidak tersedia.</p>
			{/if}
		</div>
	</div>
</div>
