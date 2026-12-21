# Contributing

Terima kasih telah berkontribusi pada **hajarkanan**.

## Prinsip Utama

1. **Kejujuran data**: jangan mengisi angka karangan untuk kolom pasar yang tidak tersedia (misalnya `foreign_buy`, `foreign_sell`, `frequency`, atau `value` resmi IDX). Tandai sebagai `null`/`unavailable`; ambil data resmi via `fetch-idx` (`curl_cffi` + opsional proxy URnetwork dengan `URNETWORK_API_KEY` dari env) atau fallback `import-idx-csv`.
2. **Jangan commit data/rahasia**: pastikan `.env`, `web/.env`, file `.har`, token bot Telegram, dan isi `data/` tetap ter-ignore oleh Git.
3. **Batas ukuran file**: setiap file source tulisan tangan (`.py`, `.go`, `.ts`, `.js`, `.svelte`, `.css`, `.html`) wajib **<= 400 baris** (target `<= 300`). Pecah berdasarkan tanggung jawab, bukan dengan memadatkan baris.
4. **Ikuti kontrak lintas layanan**: perubahan skema JSON export atau REST API harus dicatat di [CONTRACTS.md](./CONTRACTS.md).
5. **Tidak melewati anti-bot/CAPTCHA**: fetcher hanya menggunakan sumber publik sah atau file ekspor manual pengguna.

## Pengecekan Sebelum Pull Request

```bash
# Python ML
uv run --directory ml pytest -v

# Go backend (Windows: pakai gcc 64-bit MSYS2)
(cd backend && go vet ./... && go test -count=1 ./...)

# SvelteKit web
pnpm --dir web check && pnpm --dir web build
```

Pastikan semua test lulus dan workflow `.github/workflows/ci.yml` hijau.
