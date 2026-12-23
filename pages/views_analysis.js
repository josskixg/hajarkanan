(function () {
  "use strict";

  const U = window.HKUtils;
  const C = window.HKPerfCharts;

  const MODE_LABEL = {
    k1: ["1 saham / hari", "1 shm"],
    k3: ["3 saham / hari", "3 shm"],
    k5: ["5 saham / hari", "5 shm"],
    k10: ["10 saham / hari", "10 shm"],
    k15: ["15 saham / hari", "15 shm"],
    k20: ["20 saham / hari", "20 shm"],
    k30: ["30 saham / hari", "30 shm"],
    all_e05: ["Semua peluang >= 0,05", "P>=0,05"],
    all_e10: ["Semua peluang >= 0,10", "P>=0,10"],
    all_pos: ["Semua peluang positif", "P>0"],
  };

  function renderHistoryTab(data, state, onOpenChart) {
    const ms = document.getElementById("multi-strat").value;
    const grid = (((data.sim_3m_multi || {}).results) || {})[ms] || {};
    const order = ["k1", "k3", "k5", "k10", "k15", "k20", "k30", "all_e05", "all_e10", "all_pos"];
    const modes = order.filter(k => grid[k]).map(k => {
      const r4 = grid[k].rolling_04;
      const lbl = MODE_LABEL[k] || [k, k];
      return {
        key: k, label: lbl[0], shortLabel: lbl[1],
        avg: r4.avg_emiten_day, tr: r4.trades_filled, wr: r4.win_rate_pct,
        dd: r4.max_dd_pct, pnl04: r4.total_pnl_idr, eq04: r4.end_equity_idr, ret04: r4.return_pct,
      };
    });

    C.drawModeBars(document.getElementById("multi-mode-canvas"), document.getElementById("multi-mode-tip"), modes);

    document.getElementById("multi-tbody").innerHTML = modes.map(m => `<tr>
      <td style="font-family:var(--font-ui);font-weight:600">${m.label}</td>
      <td class="num">${m.avg}</td>
      <td class="num">${m.tr}</td>
      <td class="num">${m.wr == null ? "-" : U.pct1(m.wr)}</td>
      <td class="num loss">${m.dd.toFixed(2).replace(".", ",")}%</td>
      <td class="num ${m.pnl04 >= 0 ? "gain" : "loss"}"><b>${U.rpSigned(m.pnl04)}</b></td>
      <td class="num">${U.rp(m.eq04)}</td>
    </tr>`).join("");

    document.getElementById("multi-mobile").innerHTML = modes.map(m => `<div class="m-card">
      <div class="m-card-top">
        <div><div style="font-weight:700">${m.label}</div><div class="cell-sub">${m.tr} transaksi | menang ${U.pct1(m.wr)}</div></div>
        <div class="mono ${m.pnl04 >= 0 ? "gain" : "loss"}" style="font-weight:700">${U.rpSigned(m.pnl04)}</div>
      </div>
      <div class="m-card-grid" style="grid-template-columns:1fr 1fr">
        <div><span>Saldo akhir</span><strong>${U.rp(m.eq04)}</strong></div>
        <div style="text-align:right"><span>Turun terdalam</span><strong class="loss">${m.dd.toFixed(2).replace(".", ",")}%</strong></div>
      </div>
    </div>`).join("");

    document.getElementById("t2-note").textContent = (data.sim_3m || {}).t2_note || "";

    const liveStrat = (((data.sim_3m_multi || {}).live_2026_12_21) || {})[ms] || {};
    const bkSel = document.getElementById("multi-basket");
    const keys = Object.keys(liveStrat);
    if (!keys.includes(bkSel.value)) {
      bkSel.innerHTML = keys.map(k => `<option value="${k}">${(MODE_LABEL[k] || [k])[0]} (${(liveStrat[k] || {}).n_emiten || 0} terisi)</option>`).join("");
    }
    const bk = liveStrat[bkSel.value] || { orders: [] };
    let totTp1 = 0, totSl = 0;
    const rows = (bk.orders || []).map(o => {
      const m = U.calcPlan(o.entry_at || o.price, o.stop_loss, o.tp1, o.tp2, o.total_cost_idr || 0, state.buyFee, state.sellFee);
      const sh = (o.lots || 0) * 100, sf = state.sellFee / 100;
      const cost = o.total_cost_idr || (sh * (o.entry_at || o.price) * (1 + state.buyFee / 100));
      const pTp1 = sh * m.tp1 * (1 - sf) - cost;
      const pSl = sh * m.sl * (1 - sf) - cost;
      totTp1 += pTp1; totSl += pSl;
      return { o, m, pTp1, pSl };
    });

    document.getElementById("basket-meta").textContent = `${bk.n_emiten || 0} saham terbeli | Dipakai ${U.rp(bk.used_idr)} | Sisa kas ${U.rp(bk.leftover_idr)}`;
    document.getElementById("basket-facts").innerHTML = `
      <div class="fact-item"><div class="k">Modal dipakai</div><div class="v">${U.rp(bk.used_idr)}</div><div class="s">Sisa kas ${U.rp(bk.leftover_idr)}</div></div>
      <div class="fact-item"><div class="k">Jika semua kena Target 1</div><div class="v gain">${U.rpSigned(totTp1)}</div><div class="s">Perkiraan setelah biaya</div></div>
      <div class="fact-item"><div class="k">Jika semua kena Batas Rugi</div><div class="v loss">${U.rpSigned(totSl)}</div><div class="s">Perkiraan setelah biaya</div></div>
    `;

    document.getElementById("basket-tbody").innerHTML = rows.map(({ o, m, pTp1, pSl }) => `<tr class="click-row" data-sym="${o.symbol}">
      <td><b>${o.symbol}</b></td><td class="num">${o.lots}</td><td class="num">${U.rp(o.total_cost_idr)}</td>
      <td class="num">${U.pxFmt(m.entry)}</td><td class="num loss">${U.pxFmt(m.sl)}</td><td class="num gain">${U.pxFmt(m.tp1)}</td>
      <td class="num gain"><b>${U.rpSigned(pTp1)}</b></td><td class="num loss">${U.rpSigned(pSl)}</td>
    </tr>`).join("");

    document.getElementById("basket-mobile").innerHTML = rows.map(({ o, m, pTp1, pSl }) => `<button type="button" class="m-card m-card-btn" data-sym="${o.symbol}">
      <div class="m-card-top">
        <div><div class="cell-sym">${o.symbol}</div><div class="cell-sub">${o.lots} lot | ${U.rp(o.total_cost_idr)}</div></div>
        <div class="mono" style="font-weight:700">Rp ${U.pxFmt(m.entry)}</div>
      </div>
      <div class="m-card-grid" style="grid-template-columns:1fr 1fr">
        <div><span>Untung Target 1</span><strong class="gain">${U.rpSigned(pTp1)}</strong></div>
        <div style="text-align:right"><span>Rugi Batas Rugi</span><strong class="loss">${U.rpSigned(pSl)}</strong></div>
      </div>
    </button>`).join("");

    document.querySelectorAll("#basket-tbody tr, #basket-mobile .m-card-btn").forEach(el => {
      el.addEventListener("click", () => onOpenChart(ms, el.dataset.sym));
    });

    const led = (data.ledger || {}).summary || {};
    document.getElementById("led-summary").textContent = led.ready_for_live
      ? "Syarat uji coba sudah terpenuhi untuk penggunaan uang nyata."
      : `Belum siap untuk uang nyata: baru ${led.closed_trades || 0} transaksi selesai dari target minimal 30 (${led.open_trades || 0} posisi masih berjalan).`;

    const checks = [
      { label: "Transaksi selesai", v: led.closed_trades || 0, t: 30, txt: `${led.closed_trades || 0} / 30` },
      { label: "Jumlah hari uji", v: led.unique_days || 0, t: 10, txt: `${led.unique_days || 0} / 10` },
      { label: "Rasio untung/rugi", v: led.profit_factor || 0, t: 2.0, txt: `${led.profit_factor ?? "-"} / 2,0` },
      { label: "Rata-rata hasil bersih", v: (led.avg_net_ret || 0) * 100, t: 2.0, txt: `${led.avg_net_ret == null ? "-" : (led.avg_net_ret * 100).toFixed(2) + "%"} / 2%` },
    ];
    document.getElementById("led-checks").innerHTML = checks.map(ch => {
      const w = Math.max(0, Math.min(100, (ch.v / ch.t) * 100));
      return `<div class="check-item"><div class="check-top"><span>${ch.label}</span><strong class="mono">${ch.txt}</strong></div><div class="prog"><i class="${ch.v >= ch.t ? "" : "pending"}" style="width:${w.toFixed(0)}%"></i></div></div>`;
    }).join("");

    const ledEntries = (data.ledger || {}).entries || [];
    document.getElementById("led-tbody").innerHTML = ledEntries.map(e => `<tr>
      <td style="font-family:var(--font-ui)">${(U.STRAT_META[e.timeframe] || {}).short || e.timeframe}</td>
      <td>${e.signal_ts}</td><td><b>${e.symbol}</b></td>
      <td class="num">${U.pxFmt(e.signal_price)}</td>
      <td style="font-family:var(--font-ui)">${e.status === "open" ? "Berjalan" : "Selesai"}</td>
      <td class="num">${e.net_ret == null ? "-" : U.pct(e.net_ret)}</td>
    </tr>`).join("") || '<tr><td colspan="6" class="mute">Belum ada posisi tercatat.</td></tr>';
    const lm = document.getElementById("led-mobile");
    if (lm) {
      lm.innerHTML = ledEntries.map(e => `<div class="m-card">
        <div class="m-card-top">
          <div><div class="cell-sym">${e.symbol}</div><div class="cell-sub">${(U.STRAT_META[e.timeframe] || {}).name || e.timeframe} | ${e.signal_ts}</div></div>
          <div style="text-align:right"><div class="mono" style="font-weight:700">Rp ${U.pxFmt(e.signal_price)}</div><div class="cell-sub">${e.status === "open" ? "Berjalan" : "Selesai"}</div></div>
        </div>
      </div>`).join("") || '<div class="callout">Belum ada posisi tercatat.</div>';
    }

    C.drawMonthlyBars(document.getElementById("monthly-2026-canvas"), document.getElementById("monthly-2026-tip"), data.strategies || {});

    const perfRows = [];
    for (const s of U.STRAT_ORDER) {
      const obj = (data.strategies || {})[s];
      if (!obj) continue;
      for (const [rule, ev] of Object.entries(obj.daily_eval || {})) {
        perfRows.push(`<tr>
          <td style="font-family:var(--font-ui)">${U.STRAT_META[s].short}</td>
          <td>${rule}</td>
          <td class="num">${ev.trades ?? "-"}</td>
          <td class="num">${ev.wr_04 == null ? "-" : (ev.wr_04 * 100).toFixed(1) + "%"}</td>
          <td class="num ${(ev.ev_04 || 0) >= 0 ? "gain" : "loss"}">${U.pct(ev.ev_04)}</td>
          <td class="num">${ev.pf_04 ?? "-"}</td>
          <td class="num ${(ev.cum_04 || 0) >= 0 ? "gain" : "loss"}">${ev.cum_04 == null ? "-" : U.pct(ev.cum_04)}</td>
          <td class="num ${(ev.ev_06 || 0) >= 0 ? "gain" : "loss"}">${U.pct(ev.ev_06)}</td>
        </tr>`);
      }
    }
    document.getElementById("perf-tbody").innerHTML = perfRows.join("");
  }

  window.HKViewsAnalysis = { renderHistoryTab };
})();
