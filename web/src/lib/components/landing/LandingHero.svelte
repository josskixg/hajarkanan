<script lang="ts">
	import { auth } from '$lib/auth.svelte';
	import type { PublicOverview } from '$lib/types';
	import { formatDateID, formatNumber, formatPct } from '$lib/format';
	import StatusPill from '$lib/components/StatusPill.svelte';
	import { Activity, AlertTriangle, ArrowRight, RefreshCw } from 'lucide-svelte';

	interface Props {
		overview: PublicOverview | null;
		loading: boolean;
		error: string | null;
		onRetry: () => void;
	}

	let { overview, loading, error, onRetry }: Props = $props();
</script>

<section class="relative overflow-hidden border-b border-hairline bg-terminal-grid">
	<div
		class="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_left,rgba(16,185,129,0.11),transparent_52%),radial-gradient(ellipse_at_bottom_right,rgba(11,15,20,0.92),#0b0f14_70%)]"
	></div>

	<div class="relative mx-auto max-w-7xl px-4 py-14 sm:px-6 sm:py-20 lg:px-8 lg:py-24">
		<div class="grid gap-10 lg:grid-cols-12 lg:items-center">
			<div class="lg:col-span-7">
				<div class="mb-5 inline-flex flex-wrap items-center gap-2 rounded-full border border-hairline-strong bg-surface/90 px-3 py-1 text-xs text-ink-secondary">
					<span class="h-1.5 w-1.5 rounded-full bg-emerald"></span>
					<span>Riset Kuantitatif Bursa Efek Indonesia</span>
					<span class="text-hairline-strong">•</span>
					<span class="font-mono text-[11px] text-ink">≥ Rp 1 M / hari</span>
				</div>

				<h1 class="text-3xl font-bold tracking-tight text-ink sm:text-4xl lg:text-5xl lg:leading-[1.12]">
					Dataset, Skor ML Multi-Target, &amp; Uji Balik Realistis untuk Saham Likuid BEI
				</h1>

				<p class="mt-5 max-w-2xl text-sm leading-relaxed text-ink-secondary sm:text-base">
					<strong class="font-mono font-semibold text-ink">hajarkanan</strong> memisahkan alur kerja
					analitik secara disiplin: pipeline Python (DuckDB, fitur point-in-time, pelatihan &amp;
					ekspor ONNX), layanan backend Go (inferensi ONNX in-process, API REST, &amp; bot
					Telegram), serta terminal web SvelteKit mandiri ini.
				</p>

				<div class="mt-7 flex flex-wrap items-center gap-3">
					{#if auth.isAuthenticated}
						<a href="/app" class="btn-primary px-5 py-2.5 text-sm">
							<span>Masuk ke Terminal</span>
							<ArrowRight class="h-4 w-4" />
						</a>
					{:else}
						<a href="/register" class="btn-primary px-5 py-2.5 text-sm">
							<span>Buat Akun Riset</span>
							<ArrowRight class="h-4 w-4" />
						</a>
						<a href="/login" class="btn-secondary px-5 py-2.5 text-sm">
							Masuk ke Dashboard
						</a>
					{/if}
					<a
						href="#ringkasan"
						class="inline-flex items-center gap-1.5 px-3 py-2 text-sm text-ink-secondary hover:text-ink transition-colors"
					>
						<span>Lihat Status Data</span>
					</a>
				</div>

				<p class="mt-6 text-[11px] leading-relaxed text-ink-muted max-w-xl">
					Penyangkalan: Seluruh metrik, skor model, dan hasil uji balik bersifat edukatif dan
					riset semata — <span class="text-ink-secondary font-medium">bukan rekomendasi atau ajakan membeli/menjual saham</span>.
				</p>
			</div>

			<div class="lg:col-span-5">
				<div class="panel overflow-hidden shadow-2xl">
					<div class="flex items-center justify-between border-b border-hairline bg-surface-elevated/60 px-4 py-3">
						<div class="flex items-center gap-2">
							<Activity class="h-4 w-4 text-emerald" />
							<span class="text-xs font-semibold tracking-wide text-ink uppercase">
								Snapshot Publik Live
							</span>
						</div>
						{#if overview}
							<StatusPill status={overview.onnx_status} label="ONNX: {overview.onnx_status}" size="xs" />
						{:else if error}
							<StatusPill status="offline" label="API Terputus" size="xs" />
						{:else}
							<span class="text-[11px] text-ink-muted">Memuat…</span>
						{/if}
					</div>

					<div class="p-4 space-y-4">
						{#if loading}
							<div class="grid grid-cols-2 gap-3">
								{#each [0, 1, 2, 3] as idx (idx)}
									<div class="h-16 animate-pulse rounded-lg border border-hairline bg-canvas/60"></div>
								{/each}
							</div>
						{:else if error}
							<div class="rounded-lg border border-rose/30 bg-rose/8 p-3.5 text-xs text-ink-secondary">
								<div class="font-semibold text-rose">Backend belum terhubung</div>
								<p class="mt-1 leading-relaxed">{error}</p>
								<button type="button" onclick={onRetry} class="btn-secondary mt-3 py-1.5 text-xs">
									<RefreshCw class="h-3.5 w-3.5" />
									<span>Muat Ulang</span>
								</button>
							</div>
						{:else if overview}
							<div class="grid grid-cols-2 gap-3">
								<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
									<div class="text-[11px] text-ink-muted">Tanggal Data</div>
									<div class="mt-1 font-num text-sm font-semibold text-ink">
										{formatDateID(overview.as_of_date)}
									</div>
								</div>
								<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
									<div class="text-[11px] text-ink-muted">Emiten Likuid</div>
									<div class="mt-1 font-num text-sm font-semibold text-emerald">
										{formatNumber(overview.liquid_symbols_count, 0)}
										<span class="text-[11px] font-normal text-ink-muted">
											/ {formatNumber(overview.total_symbols_count, 0)}
										</span>
									</div>
								</div>
								<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
									<div class="text-[11px] text-ink-muted">Total Baris EOD</div>
									<div class="mt-1 font-num text-sm font-semibold text-ink">
										{formatNumber(overview.total_rows, 0)}
									</div>
								</div>
								<div class="rounded-lg border border-hairline bg-canvas/60 p-3">
									<div class="text-[11px] text-ink-muted">Model ONNX Aktif</div>
									<div class="mt-1 font-num text-sm font-semibold text-ink">
										{formatNumber(overview.active_models_count, 0)}
									</div>
								</div>
							</div>

							<div class="space-y-2.5 border-t border-hairline pt-3">
								<div>
									<div class="mb-1 flex items-center justify-between text-[11px]">
										<span class="text-ink-secondary">Ketersediaan Arus Asing IDX</span>
										<span class="font-num {overview.foreign_available_pct > 0 ? 'text-emerald' : 'text-amber'}">
											{formatPct(overview.foreign_available_pct, { decimals: 1 })}
										</span>
									</div>
									<div class="h-1.5 w-full overflow-hidden rounded-full bg-canvas">
										<div
											class="h-full rounded-full transition-all {overview.foreign_available_pct > 0 ? 'bg-emerald' : 'bg-amber/60'}"
											style="width: {Math.max(0, Math.min(100, overview.foreign_available_pct))}%"
										></div>
									</div>
								</div>
								<div>
									<div class="mb-1 flex items-center justify-between text-[11px]">
										<span class="text-ink-secondary">Ketersediaan Frekuensi IDX</span>
										<span class="font-num {overview.frequency_available_pct > 0 ? 'text-emerald' : 'text-amber'}">
											{formatPct(overview.frequency_available_pct, { decimals: 1 })}
										</span>
									</div>
									<div class="h-1.5 w-full overflow-hidden rounded-full bg-canvas">
										<div
											class="h-full rounded-full transition-all {overview.frequency_available_pct > 0 ? 'bg-emerald' : 'bg-amber/60'}"
											style="width: {Math.max(0, Math.min(100, overview.frequency_available_pct))}%"
										></div>
									</div>
								</div>
							</div>

							{#if overview.data_warnings && overview.data_warnings.length > 0}
								<div class="rounded-lg border border-amber/30 bg-amber/8 px-3 py-2 text-[11px] text-amber/95 space-y-1">
									{#each overview.data_warnings.slice(0, 2) as warning, idx (idx)}
										<div class="flex items-start gap-2">
											<AlertTriangle class="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber" />
											<span class="leading-snug">{warning}</span>
										</div>
									{/each}
								</div>
							{/if}
						{/if}
					</div>
				</div>
			</div>
		</div>
	</div>
</section>
