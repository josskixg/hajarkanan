(function () {
  "use strict";

  const U = window.HKUtils;
  const C = window.HKPerfCharts;

  function renderProfitTab(data, pool, state, onChoosePlan, onOpenStocks) {
    const plan = U.resolvePlanSeries(data, state.heroPlan) || U.resolvePlanSeries(data, "bsjp_idx_c2c_top1");
    if (!plan) return;
    const up = plan.totalPnl >= 0;

    document.querySelectorAll("#hero-pickers button").forEach(b => b.classList.toggle("active", b.dataset.plan === state.heroPlan));

    document.getElementById("hero-summary").innerHTML = `
      <div>
        <div class="hero-label">${plan.desc}</div>
        <div class="hero-big ${up ? "gain" : "loss"}">${U.rpSigned(plan.totalPnl)}<span class="hero-pct">${plan.returnPct >= 0 ? "+" : ""}${plan.returnPct.toFixed(2).replace(".", ",")}%</span></div>
        <p class="hero-explain">Modal awal <b class="mono">${U.rp(plan.start)}</b> menjadi <b class="mono">${U.rp(plan.end)}</b> dalam <b>${plan.days} hari bursa</b> (Nov 2026).</p>
      </div>
    `;

    document.getElementById("hero-facts").innerHTML = `
      <div class="fact-item"><div class="k">Rata-rata per hari</div><div class="v ${plan.avgDaily >= 0 ? "gain" : "loss"}">${U.rpSigned(plan.avgDaily)}</div><div class="s">Setelah dipotong biaya</div></div>
      <div class="fact-item"><div class="k">Hari untung / rugi</div><div class="v">${plan.winDays} / ${plan.lossDays}</div><div class="s">Dari ${plan.days} hari bursa</div></div>
      <div class="fact-item"><div class="k">Hari terbaik</div><div class="v gain">${plan.bestDay ? U.rpSigned(plan.bestDay.pnl_idr) : "-"}</div><div class="s">${plan.bestDay ? U.fmtDateShort(plan.bestDay.date) : "-"}</div></div>
      <div class="fact-item"><div class="k">Hari terburuk</div><div class="v loss">${plan.worstDay ? U.rpSigned(plan.worstDay.pnl_idr) : "-"}</div><div class="s">${plan.worstDay ? U.fmtDateShort(plan.worstDay.date) : "-"}</div></div>
      <div class="fact-item"><div class="k">Saham dipantau hari ini</div><div class="v">${pool.uniqueCount} saham</div><div class="s">${pool.all.length} sinyal gabungan</div></div>
    `;

    C.drawDailyPnlBars(document.getElementById("daily-pnl-canvas"), document.getElementById("daily-pnl-tip"), plan.log);
    C.drawSaldoLine(document.getElementById("saldo-line-canvas"), document.getElementById("saldo-line-tip"), plan.log, plan.start);

    document.getElementById("daily-tbl-sub").textContent = `${plan.label} | ${plan.winDays} hari untung, ${plan.lossDays} hari rugi.`;
    const maxAbs = Math.max(1, ...plan.log.map(d => Math.abs(d.pnl_idr || 0)));

    document.getElementById("daily-tbody").innerHTML = plan.log.map(d => {
      const syms = (d.orders || []).filter(o => o.lots > 0).map(o => `${o.symbol} (${o.lots} lot)`).join(", ") || "Tidak ada transaksi";
      const pos = (d.pnl_idr || 0) >= 0;
      const bw = Math.round((Math.abs(d.pnl_idr || 0) / maxAbs) * 100);
      return `<tr>
        <td class="nowrap">${U.fmtDateShort(d.date)}</td>
        <td style="font-family:var(--font-ui)">${syms}</td>
        <td class="num nowrap">${U.rp(d.used_idr)}</td>
        <td class="num nowrap"><span class="pnl-inline"><span class="mini-bar"><i style="width:${bw}%;background:${pos ? "var(--gain)" : "var(--loss)"}"></i></span><b class="${pos ? "gain" : "loss"}">${U.rpSigned(d.pnl_idr)}</b></span></td>
        <td class="num nowrap">${U.rp(d.end_equity_idr)}</td>
      </tr>`;
    }).join("");

    document.getElementById("daily-mobile").innerHTML = plan.log.map(d => {
      const syms = (d.orders || []).filter(o => o.lots > 0).map(o => `${o.symbol} (${o.lots} lot)`).join(", ") || "Tidak ada transaksi";
      const pos = (d.pnl_idr || 0) >= 0;
      return `<div class="m-card">
        <div class="m-card-top">
          <div><div class="cell-sym">${U.fmtDateShort(d.date)}</div><div class="cell-sub">${syms}</div></div>
          <div class="mono ${pos ? "gain" : "loss"}" style="font-weight:700;font-size:14px">${U.rpSigned(d.pnl_idr)}</div>
        </div>
        <div class="m-card-grid" style="grid-template-columns:1fr 1fr">
          <div><span>Modal dipakai</span><strong>${U.rp(d.used_idr)}</strong></div>
          <div style="text-align:right"><span>Saldo akhir</span><strong>${U.rp(d.end_equity_idr)}</strong></div>
        </div>
      </div>`;
    }).join("");

    document.getElementById("strat-compare").innerHTML = U.STRAT_ORDER.map(s => {
      const m = U.STRAT_META[s];
      const pl = U.resolvePlanSeries(data, m.planKey);
      const mo = (data.strategies || {})[s] ? ((data.strategies[s].monthly_2026 || {})) : {};
      const mVal = k => {
        const v = ((mo[k] || {}).top3_all || {}).cum_04;
        return v == null ? "-" : `<strong class="${v >= 0 ? "gain" : "loss"}">${U.pct(v)}</strong>`;
      };
      const cnt = (pool.byStrat[s] || []).length;
      const isUp = pl && pl.totalPnl >= 0;
      return `<div class="strat-card">
        <div>
          <h3>${m.name}</h3>
          <div class="when">${m.when} | ${m.rulePlain}</div>
        </div>
        <div class="big-pnl ${isUp ? "gain" : "loss"}">${pl ? U.rpSigned(pl.totalPnl) : "-"}</div>
        <div class="dim" style="font-size:12px">Nov 2026 (${pl ? (pl.returnPct >= 0 ? "+" : "") + pl.returnPct.toFixed(2).replace(".", ",") + "%" : "-"}) | ${pl ? pl.winDays + " hari untung, " + pl.lossDays + " rugi" : ""}</div>
        <div class="months">
          <div><span>Okt (top-3)</span>${mVal("2026-10")}</div>
          <div><span>Nov (top-3)</span>${mVal("2026-11")}</div>
          <div><span>Des (top-3)</span>${mVal("2026-12")}</div>
        </div>
        <button class="btn sm" type="button" data-open-strat="${s}">Lihat ${cnt} saham pilihan</button>
      </div>`;
    }).join("");

    document.querySelectorAll("[data-open-strat]").forEach(btn => {
      btn.addEventListener("click", () => onOpenStocks(btn.dataset.openStrat));
    });
  }

  function renderStocksTab(data, pool, state, onOpenChart) {
    const counts = {
      all: pool.all.length,
      bsjp_idx_c2c: (pool.byStrat.bsjp_idx_c2c || []).length,
      bpjs_clean_16: (pool.byStrat.bpjs_clean_16 || []).length,
      bsjp_idx_09: (pool.byStrat.bsjp_idx_09 || []).length,
    };
    document.getElementById("scr-sub").textContent = `Menampilkan ${pool.all.length} sinyal dari ${pool.uniqueCount} kode saham BEI (data 21 Des 2026, sebelumnya dibatasi 10/strategi).`;
    document.getElementById("scr-strat-btns").innerHTML = [
      { id: "all", label: `Semua (${counts.all})` },
      ...U.STRAT_ORDER.map(s => ({ id: s, label: `${U.STRAT_META[s].short} (${counts[s]})` })),
    ].map(x => `<button type="button" class="btn sm quiet ${state.scrStrat === x.id ? "active" : ""}" data-sstrat="${x.id}">${x.label}</button>`).join("");
    document.querySelectorAll("#scr-strat-btns button").forEach(b => {
      b.addEventListener("click", () => { state.scrStrat = b.dataset.sstrat; renderStocksTab(data, pool, state, onOpenChart); });
    });

    const q = state.scrQuery.trim().toUpperCase();
    const list = state.scrStrat === "all" ? pool.all : (pool.byStrat[state.scrStrat] || []);
    let rows = list.map(r => {
      const tp = r.trade_plan || {};
      const m = U.calcPlan(tp.entry_at || r.ref_price, tp.stop_loss, tp.tp1, tp.tp2, state.scrCap, state.buyFee, state.sellFee);
      return { r, m, tp };
    }).filter(({ r, m }) => {
      if (q && !r.symbol.includes(q)) return false;
      if (state.scrLevel === "bagus" && r.level.rank < 3) return false;
      if (state.scrLevel === "cukup" && r.level.rank < 2) return false;
      if (state.scrAfford && m.lots < 1) return false;
      return true;
    });

    if (state.scrDedup) {
      const best = new Map();
      for (const it of rows) {
        const prev = best.get(it.r.symbol);
        if (!prev || it.r.edge > prev.r.edge) best.set(it.r.symbol, it);
      }
      rows = Array.from(best.values());
    }

    const dir = state.scrSortDir === "asc" ? 1 : -1;
    rows.sort((a, b) => {
      const val = x => {
        switch (state.scrSort) {
          case "symbol": return x.r.symbol;
          case "entry": return x.m.entry;
          case "sl_pct": return x.m.slNet;
          case "tp1_pct": return x.m.tp1Net;
          case "tp1_pnl": return x.m.tp1Pnl;
          case "sl_pnl": return x.m.slPnl;
          case "lots": return x.m.lots;
          default: return x.r.edge;
        }
      };
      const va = val(a), vb = val(b);
      return typeof va === "string" ? va.localeCompare(vb) * dir : ((va || 0) - (vb || 0)) * dir;
    });

    document.querySelectorAll("#scr-thead-row th.sortable").forEach(th => {
      const act = th.dataset.sort === state.scrSort;
      th.classList.toggle("sort-active", act);
      th.classList.toggle("sort-asc", act && state.scrSortDir === "asc");
    });

    const uniqN = new Set(rows.map(x => x.r.symbol)).size;
    const avgTp1 = rows.length ? rows.reduce((s, x) => s + x.m.tp1Pnl, 0) / rows.length : 0;
    const affordN = rows.filter(x => x.m.lots >= 1).length;
    document.getElementById("scr-meta").innerHTML = `
      <span>Tampil: <strong>${rows.length} baris</strong> (${uniqN} saham unik)</span>
      <span>Cukup 1 lot di ${U.rp(state.scrCap)}: <strong>${affordN}</strong></span>
      <span>Rata-rata perkiraan untung Target 1: <strong class="gain">${U.rpShort(avgTp1)}</strong></span>
    `;

    document.getElementById("scr-tbody").innerHTML = rows.map(({ r, m }) => `
      <tr class="click-row" data-strat="${r.strategy}" data-sym="${r.symbol}">
        <td><div class="cell-sym">${r.symbol}</div><div class="cell-sub">${r.ref_value_idr > 0 ? "Transaksi Rp " + (r.ref_value_idr / 1e9).toFixed(1) + " M" : "Dari simulasi"}</div></td>
        <td class="nowrap">${U.STRAT_META[r.strategy].short}</td>
        <td class="num mono nowrap"><b>${U.pxFmt(m.entry)}</b></td>
        <td class="num mono nowrap loss">${U.pxFmt(m.sl)} <span class="mute">(${U.pct(m.slNet)})</span></td>
        <td class="num mono nowrap gain">${U.pxFmt(m.tp1)} <span class="mute">(${U.pct(m.tp1Net)})</span></td>
        <td class="num mono nowrap gain"><b>${m.lots >= 1 ? U.rpSigned(m.tp1Pnl) : "-"}</b></td>
        <td class="num mono nowrap loss">${m.lots >= 1 ? U.rpSigned(m.slPnl) : "-"}</td>
        <td class="num mono nowrap">${m.lots >= 1 ? m.lots + " lot" : '<span class="loss">Kurang</span>'}</td>
        <td class="num nowrap"><span class="tag-plain ${r.level.cls}">${r.level.label}</span> <span class="mute mono">${(r.p_up * 100).toFixed(0)}%</span></td>
      </tr>
    `).join("") || `<tr><td colspan="9" class="mute" style="text-align:center;padding:24px">Tidak ada saham yang cocok. Hapus pencarian atau ubah filter.</td></tr>`;

    document.getElementById("scr-mobile").innerHTML = rows.map(({ r, m }) => `
      <button type="button" class="m-card m-card-btn" data-strat="${r.strategy}" data-sym="${r.symbol}">
        <div class="m-card-top">
          <div><div class="cell-sym">${r.symbol} <span class="tag-plain ${r.level.cls}" style="margin-left:6px">${r.level.label}</span></div><div class="cell-sub">${U.STRAT_META[r.strategy].name}</div></div>
          <div style="text-align:right"><div class="mono" style="font-weight:700;font-size:14px">Rp ${U.pxFmt(m.entry)}</div><div class="cell-sub">Peluang naik ${(r.p_up * 100).toFixed(0)}%</div></div>
        </div>
        <div class="m-card-grid">
          <div><span>Untung (Target 1)</span><strong class="gain">${m.lots >= 1 ? U.rpShort(m.tp1Pnl) : "Modal kurang"}</strong></div>
          <div><span>Rugi (Batas Rugi)</span><strong class="loss">${m.lots >= 1 ? U.rpShort(m.slPnl) : "-"}</strong></div>
          <div><span>Batas Rugi</span><strong class="loss">${U.pxFmt(m.sl)}</strong></div>
          <div><span>Target 1</span><strong class="gain">${U.pxFmt(m.tp1)}</strong></div>
          <div><span>Bisa beli</span><strong>${m.lots >= 1 ? m.lots + " lot" : "0 lot"}</strong></div>
          <div><span>Untung / Rugi</span><strong>1 : ${m.rr1.toFixed(1)}</strong></div>
        </div>
      </button>
    `).join("") || `<div class="callout">Tidak ada saham yang cocok. Hapus kata kunci pencarian atau ubah filter.</div>`;

    document.querySelectorAll("#scr-tbody tr.click-row, #scr-mobile .m-card-btn").forEach(el => {
      el.addEventListener("click", () => onOpenChart(el.dataset.strat, el.dataset.sym));
    });

    document.getElementById("scr-tech-note").innerHTML = `
      Harga batas rugi dan target untung dihitung otomatis dari rentang gerak harian saham (ATR-14) yang disesuaikan fraksi harga BEI, dikurangi biaya beli 0,15% dan jual 0,25%. Angka ini panduan risiko, bukan prediksi harga pasti.<br/>
      Cakupan data statis saat ini: <b>${pool.uniqueCount} kode saham unik (${pool.all.length} sinyal)</b> dari snapshot <code>pages/data.json</code> (Sore-Pagi: ${pool.byStrat.bsjp_idx_09.length}, Sore-Sore: ${pool.byStrat.bsjp_idx_c2c.length}, Pagi-Sore: ${pool.byStrat.bpjs_clean_16.length}). Script harian <code>ml/scripts/run_bsjp_bpjs_daily.py</code> sudah diperbarui agar ekspor berikutnya memuat seluruh ~225 saham likuid tanpa dipotong 10 saham; model ONNX BSJP/BPJS belum tersedia di komputer lokal ini sehingga skor sisa saham belum bisa dihitung ulang.
    `;
    window.__HK_LAST_SCR_ROWS__ = rows;
  }

  window.HKViewsOverview = { renderProfitTab, renderStocksTab };
})();
