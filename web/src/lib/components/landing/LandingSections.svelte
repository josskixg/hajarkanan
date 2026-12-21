<script lang="ts">
	import { BarChart3, Bell, Cpu, Database, Filter, Layers, Server, ShieldCheck } from 'lucide-svelte';
</script>

<section id="arsitektur" class="border-y border-hairline bg-surface/40">
	<div class="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
		<div class="max-w-2xl mb-8">
			<h2 class="text-xl font-bold tracking-tight text-ink sm:text-2xl">
				Arsitektur Tiga Layanan Terpisah
			</h2>
			<p class="mt-1.5 text-sm text-ink-secondary">
				Setiap komponen berkomunikasi melalui kontrak JSON/ONNX dan HTTP REST API yang jelas
				tanpa saling menempel atau mencampur runtime.
			</p>
		</div>

		<div class="grid gap-4 lg:grid-cols-3">
			<div class="panel p-5 flex flex-col">
				<div class="flex items-center justify-between mb-4">
					<div class="flex h-10 w-10 items-center justify-center rounded-lg border border-sky/30 bg-sky/10 text-sky">
						<Database class="h-5 w-5" />
					</div>
					<span class="font-mono text-[11px] text-ink-muted">01 · PYTHON (ml/)</span>
				</div>
				<h3 class="text-base font-semibold text-ink">Dataset, Fitur &amp; Pelatihan ML</h3>
				<p class="mt-2 text-xs leading-relaxed text-ink-secondary">
					Menarik data EOD ke DuckDB &amp; Parquet, menerapkan filter likuiditas point-in-time
					(median nilai 20 hari ≥ Rp 1 M), melatih model klasifikasi/regresi/ranking/anomali
					dengan purged walk-forward CV, dan mengekspor <code class="font-mono text-ink">.onnx</code> serta <code class="font-mono text-ink">feature_snapshot.json</code>.
				</p>
				<div class="mt-auto pt-4 flex flex-wrap gap-1.5 text-[10px] font-mono text-ink-muted">
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">DuckDB</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">Parquet</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">LightGBM</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">ONNX + Golden</span>
				</div>
			</div>

			<div class="panel p-5 flex flex-col">
				<div class="flex items-center justify-between mb-4">
					<div class="flex h-10 w-10 items-center justify-center rounded-lg border border-emerald/30 bg-emerald/10 text-emerald">
						<Server class="h-5 w-5" />
					</div>
					<span class="font-mono text-[11px] text-ink-muted">02 · GO (backend/)</span>
				</div>
				<h3 class="text-base font-semibold text-ink">Inferensi ONNX, REST API &amp; Bot</h3>
				<p class="mt-2 text-xs leading-relaxed text-ink-secondary">
					Memuat model ONNX secara in-process dengan validasi parity terhadap vektor referensi
					Python, mengelola autentikasi sesi cookie HTTP-only di SQLite, menjalankan scheduler
					harian WIB, dan mengirim notifikasi watchlist ke Telegram.
				</p>
				<div class="mt-auto pt-4 flex flex-wrap gap-1.5 text-[10px] font-mono text-ink-muted">
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">ONNX Runtime</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">SQLite</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">REST /api/v1</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">Telegram Bot</span>
				</div>
			</div>

			<div class="panel p-5 flex flex-col">
				<div class="flex items-center justify-between mb-4">
					<div class="flex h-10 w-10 items-center justify-center rounded-lg border border-amber/30 bg-amber/10 text-amber">
						<BarChart3 class="h-5 w-5" />
					</div>
					<span class="font-mono text-[11px] text-ink-muted">03 · SVELTEKIT (web/)</span>
				</div>
				<h3 class="text-base font-semibold text-ink">Terminal Web Mandiri</h3>
				<p class="mt-2 text-xs leading-relaxed text-ink-secondary">
					Antarmuka terpisah penuh (tidak di-embed ke binary Go) yang memanggil backend via
					<code class="font-mono text-ink">PUBLIC_API_BASE_URL</code>. Menyediakan halaman publik,
					screener harian interaktif, grafik candlestick, arus asing jujur, leaderboard model,
					serta pairing Telegram.
				</p>
				<div class="mt-auto pt-4 flex flex-wrap gap-1.5 text-[10px] font-mono text-ink-muted">
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">SvelteKit 2</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">Svelte 5</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">TypeScript</span>
					<span class="rounded border border-hairline bg-canvas px-2 py-0.5">Tailwind v4</span>
				</div>
			</div>
		</div>
	</div>
</section>

<section id="fitur" class="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
	<div class="grid gap-8 lg:grid-cols-12">
		<div class="lg:col-span-7">
			<h2 class="text-xl font-bold tracking-tight text-ink sm:text-2xl mb-6">
				Kapabilitas Utama Terminal
			</h2>
			<div class="grid gap-4 sm:grid-cols-2">
				<div class="panel-subtle p-4">
					<Filter class="h-4.5 w-4.5 text-emerald mb-2.5" />
					<h3 class="text-sm font-semibold text-ink">Filter Likuiditas Point-in-Time</h3>
					<p class="mt-1 text-xs leading-relaxed text-ink-secondary">
						Menggunakan median nilai transaksi 20 hari bursa ≥ Rp 1 miliar pada setiap tanggal
						guna menekan survivorship &amp; look-ahead bias.
					</p>
				</div>
				<div class="panel-subtle p-4">
					<Cpu class="h-4.5 w-4.5 text-emerald mb-2.5" />
					<h3 class="text-sm font-semibold text-ink">Skor Multi-Target &amp; Parity ONNX</h3>
					<p class="mt-1 text-xs leading-relaxed text-ink-secondary">
						Menggabungkan klasifikasi, peringkat, regresi, serta deteksi anomali dengan
						verifikasi golden vector antara Python dan Go.
					</p>
				</div>
				<div class="panel-subtle p-4">
					<Layers class="h-4.5 w-4.5 text-emerald mb-2.5" />
					<h3 class="text-sm font-semibold text-ink">Transparansi Data Kosong</h3>
					<p class="mt-1 text-xs leading-relaxed text-ink-secondary">
						Jika sumber publik IDX memblokir arus asing atau frekuensi, sistem menandai
						<code class="font-mono text-amber">Belum tersedia</code> — tidak pernah dipalsukan menjadi 0.
					</p>
				</div>
				<div class="panel-subtle p-4">
					<Bell class="h-4.5 w-4.5 text-emerald mb-2.5" />
					<h3 class="text-sm font-semibold text-ink">Watchlist &amp; Alert Telegram</h3>
					<p class="mt-1 text-xs leading-relaxed text-ink-secondary">
						Tautkan akun Anda dengan kode pairing sekali pakai untuk menerima ringkasan harian
						emiten pantauan langsung di Telegram.
					</p>
				</div>
			</div>
		</div>

		<div id="metodologi" class="lg:col-span-5">
			<div class="panel h-full p-5 flex flex-col">
				<div class="flex items-center gap-2 mb-3">
					<ShieldCheck class="h-5 w-5 text-amber" />
					<h3 class="text-base font-semibold text-ink">Asumsi BEI &amp; Penyangkalan Riset</h3>
				</div>
				<ul class="space-y-2.5 text-xs text-ink-secondary leading-relaxed">
					<li class="flex items-start gap-2">
						<span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald"></span>
						<span>Biaya transaksi uji balik: <strong class="text-ink font-num">fee beli 0,15%</strong> dan <strong class="text-ink font-num">fee jual 0,25%</strong>.</span>
					</li>
					<li class="flex items-start gap-2">
						<span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald"></span>
						<span>Pembulatan transaksi sesuai <strong class="text-ink">1 lot = 100 lembar</strong> serta aturan fraksi harga 5 tingkat IDX.</span>
					</li>
					<li class="flex items-start gap-2">
						<span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald"></span>
						<span>Penyaringan kondisi batas ARA/ARB dan validasi silang <strong class="text-ink">Purged Walk-Forward CV</strong>.</span>
					</li>
					<li class="flex items-start gap-2">
						<span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber"></span>
						<span>Kinerja masa lalu maupun simulasi uji balik tidak menjamin hasil di masa depan. Platform ini <strong class="text-ink">bukan rekomendasi atau ajakan membeli/menjual saham</strong>.</span>
					</li>
				</ul>

				<div class="mt-auto pt-6 flex flex-wrap gap-2">
					<a href="/register" class="btn-primary flex-1">Mulai Gunakan</a>
					<a href="/login" class="btn-secondary flex-1">Masuk</a>
				</div>
			</div>
		</div>
	</div>
</section>
