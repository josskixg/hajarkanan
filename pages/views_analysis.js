(function () {
  "use strict";

  const U = window.HKUtils;
  const C = window.HKPerfCharts;

  function renderMultiTab(data, state, onOpenChart) {
    const ms = document.getElementById("multi-strat").value;
    const grid = (((data.sim_3m_multi || {}).results) || {})[ms] || {};
    const order = ["k1", "k3", "k5", "k10", "k15", "k20", "k30", "all_e05", "all_e10", "all_pos"];
    const modes = order.filter(k => grid[k]).map(k => {
      const r4 = grid[k].rolling_04, r6 = grid[k].rolling_06;
      return {
        key: k, avg: r4.avg_emiten_day, uniq: r4.unique_emiten, tr: r4.trades_filled,
        wr: r4.win_rate_pct, dd: r4.max_dd_pct, pnl04: r4.total_pnl_idr, eq04: r4.end_equity_idr,
        ret04: r4.return_pct, flatPnl: grid[k].flat_04_pnl, ret06: r6.return_pct,
      };
    });

    const best = modes.reduce((acc, m) => (!acc || m.pnl04 > acc.pnl04 ? m : acc), null);
    const safest = modes.reduce((acc, m) => (!acc || m.dd > acc.dd ? m : acc), null);
    const bestWr = modes.reduce((acc, m) => (!acc || (m.wr || 0) > (acc.wr || 0) ? m : acc), null);
    document.getElementById("multi-kpis").innerHTML = best ? `
      <div class="stat-tile"><div class="lbl">Profit Tertinggi (0,40%)</div><div class="val ${best.pnl04 >= 0 ? "gain" : "loss"}">${U.rpSigned(best.pnl04)}</div><div class="sub">Mode ${best.key} (${best.ret04 >= 0 ? "+" : ""}${best.ret04.toFixed(2).replace(".", ",")}%)</div></div>
      <div class="stat-tile"><div class="lbl">Win Rate Tertinggi</div><div class="val gain">${U.pctPlain(bestWr.wr)}</div><div class="sub">Mode ${bestWr.key} (${bestWr.tr} trade)</div></div>
      <div class="stat-tile"><div class="lbl">Drawdown Terkecil</div><div class="val accent">${safest.dd.toFixed(2).replace(".", ",")}%</div><div class="sub">Mode ${safest.key} (${safest.avg} emiten/hr)</div></div>
      <div class="stat-tile"><div class="lbl">Stress Fee 0,60%</div><div class="val ${best.ret06 >= 0 ? "gain" : "loss"}">${best.ret06 >= 0 ? "+" : ""}${best.ret06.toFixed(2).replace(".", ",")}%</div><div class="sub">Pada mode ${best.key}</div></div>
    ` : "";

    C.drawModeComparison(
      document.getElementById("multi-mode-canvas"),
      document.getElementById("multi-mode-tip"),
      modes
    );

    document.getElementById("multi-tbody").innerHTML = modes.map(m => `<tr>
      <td><b>${m.key}</b></td>
      <td class="num">${m.avg}</td>
      <td class="num">${m.uniq}</td>
      <td class="num">${m.tr}</td>
      <td class="num">${m.wr == null ? "-" : U.pctPlain(m.wr)}</td>
      <td class="num loss">${m.dd.toFixed(2).replace(".", ",")}%</td>
      <td class="num ${m.pnl04 >= 0 ? "gain" : "loss"}"><b>${U.rpSigned(m.pnl04)}</b></td>
      <td class="num ${m.ret04 >= 0 ? "gain" : "loss"}">${U.rp(m.eq04)} (${m.ret04 >= 0 ? "+" : ""}${m.ret04.toFixed(2)}%)</td>
      <td class="num ${m.flatPnl >= 0 ? "gain" : "loss"}">${U.rpSigned(m.flatPnl)}</td>
      <td class="num ${m.ret06 >= 0 ? "gain" : "loss"}">${m.ret06 >= 0 ? "+" : ""}${m.ret06.toFixed(2)}%</td>
    </tr>`).join("");

    const liveStrat = (((data.sim_3m_multi || {}).live_2026_12_21) || {})[ms] || {};
    const bkSel = document.getElementById("multi-basket");
    const keys = Object.keys(liveStrat);
    if (!keys.includes(bkSel.value)) {
      bkSel.innerHTML = keys.map(k => `<option value="${k}">${k} (${(liveStrat[k] || {}).n_emiten || 0} emiten)</option>`).join("");
    }
    const bk = liveStrat[bkSel.value] || { orders: [] };
    const orders = bk.orders || [];
    let totTp1 = 0, totTp2 = 0, totSl = 0;
    const enriched = orders.map(o => {
      const m = U.calcPlan(o.entry_at || o.price, o.stop_loss, o.tp1, o.tp2, o.total_cost_idr || 0, state.buyFee, state.sellFee);
      const shares = (o.lots || 0) * 100;
      const sf = state.sellFee / 100;
      const cost = o.total_cost_idr || (shares * (o.entry_at || o.price) * (1 + state.buyFee / 100));
      const pTp1 = shares * m.tp1 * (1 - sf) - cost;
      const pTp2 = shares * m.tp2 * (1 - sf) - cost;
      const pSl = shares * m.sl * (1 - sf) - cost;
      totTp1 += pTp1; totTp2 += pTp2; totSl += pSl;
      return { o, m, pTp1, pTp2, pSl };
    });

    document.getElementById("basket-meta").textContent = `${bk.n_emiten || 0} emiten terisi | Dipakai ${U.rp(bk.used_idr)} | Sisa kas ${U.rp(bk.leftover_idr)} | Skip ${bk.skipped || 0}`;
    document.getElementById("basket-kpis").innerHTML = `
      <div class="stat-tile"><div class="lbl">Modal Terpakai</div><div class="val">${U.rp(bk.used_idr)}</div><div class="sub">Sisa kas ${U.rp(bk.leftover_idr)}</div></div>
      <div class="stat-tile"><div class="lbl">Potensi Basket @ TP1</div><div class="val gain">${U.rpSigned(totTp1)}</div><div class="sub">${bk.used_idr > 0 ? U.pct(totTp1 / bk.used_idr) : "-"} jika semua kena TP1</div></div>
      <div class="stat-tile"><div class="lbl">Potensi Basket @ TP2</div><div class="val gain">${U.rpSigned(totTp2)}</div><div class="sub">${bk.used_idr > 0 ? U.pct(totTp2 / bk.used_idr) : "-"} (template ATR-14)</div></div>
      <div class="stat-tile"><div class="lbl">Risiko Basket @ SL</div><div class="val loss">${U.rpSigned(totSl)}</div><div class="sub">${bk.used_idr > 0 ? U.pct(totSl / bk.used_idr) : "-"} jika semua kena SL</div></div>
    `;

    document.getElementById("basket-tbody").innerHTML = enriched.map(({ o, m, pTp1, pSl }) => `<tr class="click-row" data-sym="${o.symbol}">
      <td class="sticky-sym"><b>${o.symbol}</b></td>
      <td class="num">${o.lots}</td>
      <td class="num">${U.rp(o.total_cost_idr)}</td>
      <td class="num">${U.pxFmt(m.entry)}</td>
      <td class="num loss">${U.pxFmt(m.sl)}</td>
      <td class="num gain">${U.pxFmt(m.tp1)}</td>
      <td class="num gain">${U.pxFmt(m.tp2)}</td>
      <td class="num gain"><b>${U.rpSigned(pTp1)}</b></td>
      <td class="num loss">${U.rpSigned(pSl)}</td>
      <td class="num">${o.edge >= 0 ? "+" : ""}${Number(o.edge).toFixed(4)}</td>
    </tr>`).join("");
    document.querySelectorAll("#basket-tbody tr").forEach(tr => {
      tr.addEventListener("click", () => onOpenChart(ms, tr.dataset.sym));
    });

    const plans = (data.sim_3m || {}).plans || {};
    const psel = document.getElementById("plan-sel");
    if (!psel.options.length) {
      psel.innerHTML = Object.keys(plans).map(k => `<option value="${k}">${plans[k].title}</option>`).join("");
    }
    const p = plans[psel.value];
    if (p) {
      const r = p.rolling_04;
      document.getElementById("plan-summary").textContent = `${U.rp(r.start_capital_idr)} -> ${U.rp(r.end_equity_idr)} (${U.rpSigned(r.total_pnl_idr)} | ${r.return_pct >= 0 ? "+" : ""}${r.return_pct.toFixed(2)}%) | WR ${U.pctPlain(r.win_rate_pct)} (${r.trades_won}/${r.trades_filled})`;
      const maxAbs = Math.max(1, ...r.daily_log.map(d => Math.abs(d.pnl_idr || 0)));
      document.getElementById("plan-tbody").innerHTML = r.daily_log.map(d => {
        const txt = d.orders.length ? d.orders.map(o => o.lots > 0 ? `${o.symbol}(${o.lots}l@${U.pxFmt(o.price)})` : `${o.symbol}(skip)`).join(", ") : "cash";
        const bw = Math.round((Math.abs(d.pnl_idr || 0) / maxAbs) * 100);
        const col = d.pnl_idr >= 0 ? "var(--gain)" : "var(--loss)";
        return `<tr>
          <td>${d.date}</td>
          <td style="font-family:var(--font-body)">${txt}</td>
          <td class="num">${U.rp(d.used_idr)}</td>
          <td class="num"><div class="pnl-bar-wrap"><span class="pnl-mini"><i style="width:${bw}%;background:${col}"></i></span><b class="${d.pnl_idr >= 0 ? "gain" : "loss"}">${U.rpSigned(d.pnl_idr)}</b></div></td>
          <td class="num">${U.rp(d.end_equity_idr)}</td>
        </tr>`;
      }).join("");
    }
    document.getElementById("t2-note").textContent = (data.sim_3m || {}).t2_note || "";
  }

  function renderPerfTab(data) {
    const flt = document.getElementById("perf-filter").value;
    const strats = flt === "all" ? U.STRAT_ORDER : [flt];

    document.getElementById("perf-baseline").innerHTML = strats.map(s => {
      const obj = (data.strategies || {})[s] || {};
      const cl = obj.classification || {};
      const bs = obj.random_baseline || {};
      return `<div class="stat-tile">
        <div class="lbl">${U.STRAT_META[s].name} | ${obj.oof_date_min || "-"} .. ${obj.oof_date_max || "-"}</div>
        <div class="val" style="font-size:13.5px">AUC Up ${cl.up_auc ?? "-"} / Dn ${cl.dn_auc ?? "-"}</div>
        <div class="sub">Random baseline 0,40%: ${U.pct(bs.ev_04)} | WR ${bs.wr_04 == null ? "-" : (bs.wr_04 * 100).toFixed(1) + "%"}</div>
      </div>`;
    }).join("");

    const rows = [];
    for (const s of strats) {
      const obj = (data.strategies || {})[s];
      if (!obj) continue;
      for (const [rule, ev] of Object.entries(obj.daily_eval || {})) {
        const nov = (((obj.monthly_2026 || {})["2026-11"] || {}).top3_all || {}).cum_04;
        rows.push(`<tr>
          <td><b>${U.STRAT_META[s].name}</b></td>
          <td>${rule}</td>
          <td class="num">${ev.trades ?? "-"}</td>
          <td class="num">${ev.avg_trades_mo ?? "-"}</td>
          <td class="num">${ev.wr_04 == null ? "-" : (ev.wr_04 * 100).toFixed(1) + "%"}</td>
          <td class="num ${(ev.ev_04 || 0) >= 0 ? "gain" : "loss"}">${U.pct(ev.ev_04)}</td>
          <td class="num">${ev.pf_04 ?? "-"}</td>
          <td class="num ${(ev.cum_04 || 0) >= 0 ? "gain" : "loss"}"><b>${ev.cum_04 == null ? "-" : U.pct(ev.cum_04)}</b></td>
          <td class="num ${(ev.ev_06 || 0) >= 0 ? "gain" : "loss"}">${U.pct(ev.ev_06)}</td>
          <td class="num ${(ev.cum_06 || 0) >= 0 ? "gain" : "loss"}">${ev.cum_06 == null ? "-" : U.pct(ev.cum_06)}</td>
          <td class="num">${nov == null ? "-" : U.pct(nov)}</td>
        </tr>`);
      }
    }
    document.getElementById("perf-tbody").innerHTML = rows.join("");

    const mRows = [];
    for (const s of strats) {
      const monthly = ((data.strategies || {})[s] || {}).monthly_2026 || {};
      for (const mo of Object.keys(monthly).sort()) {
        for (const [rk, mv] of Object.entries(monthly[mo] || {})) {
          mRows.push(`<tr>
            <td><b>${U.STRAT_META[s].name}</b></td>
            <td>${mo}</td>
            <td>${rk}</td>
            <td class="num">${mv.trades ?? "-"}</td>
            <td class="num">${mv.wr_04 == null ? "-" : (mv.wr_04 * 100).toFixed(1) + "%"}</td>
            <td class="num ${(mv.ev_04 || 0) >= 0 ? "gain" : "loss"}">${U.pct(mv.ev_04)}</td>
            <td class="num ${(mv.cum_04 || 0) >= 0 ? "gain" : "loss"}"><b>${mv.cum_04 == null ? "-" : U.pct(mv.cum_04)}</b></td>
          </tr>`);
        }
      }
    }
    document.getElementById("monthly-tbody").innerHTML = mRows.join("");

    const led = (data.ledger || {}).summary || {};
    const rdy = !!led.ready_for_live;
    const rb = document.getElementById("led-ready-badge");
    rb.textContent = rdy ? "Siap Live" : "Belum Siap Live";
    rb.className = "badge " + (rdy ? "gain" : "loss");
    document.getElementById("led-summary").textContent = `Total ${led.total_signals ?? 0} | Open ${led.open_trades ?? 0} | Closed ${led.closed_trades ?? 0} | PF ${led.profit_factor ?? "-"} | Cum Net ${U.pct(led.cumulative_net_ret ?? 0)}`;

    const checks = [
      { label: "Closed trades", val: led.closed_trades || 0, target: 30, txt: `${led.closed_trades || 0} / 30` },
      { label: "Unique days", val: led.unique_days || 0, target: 10, txt: `${led.unique_days || 0} / 10` },
      { label: "Profit factor", val: led.profit_factor || 0, target: 2.0, txt: `${led.profit_factor ?? "-"} / 2,0` },
      { label: "Avg net ret", val: (led.avg_net_ret || 0) * 100, target: 2.0, txt: `${led.avg_net_ret == null ? "-" : (led.avg_net_ret * 100).toFixed(2) + "%"} / 2,0%` },
      { label: "Wilson CI 95% low", val: (led.wilson_ci_95_low || 0) * 100, target: 55, txt: `${led.wilson_ci_95_low == null ? "-" : (led.wilson_ci_95_low * 100).toFixed(1) + "%"} / 55%` },
    ];
    document.getElementById("led-checks").innerHTML = checks.map(ch => {
      const pctW = Math.max(0, Math.min(100, (ch.val / ch.target) * 100));
      const ok = ch.val >= ch.target;
      return `<div class="check-item">
        <div class="check-top"><span>${ch.label}</span><strong class="mono ${ok ? "gain" : "amber"}">${ch.txt}</strong></div>
        <div class="prog-track"><div class="prog-fill ${ok ? "done" : "miss"}" style="width:${pctW.toFixed(0)}%"></div></div>
      </div>`;
    }).join("");

    document.getElementById("led-tbody").innerHTML = ((data.ledger || {}).entries || []).map(e => `<tr>
      <td>${e.timeframe}</td>
      <td>${e.signal_ts}</td>
      <td><b>${e.symbol}</b></td>
      <td class="num">${U.pxFmt(e.signal_price)}</td>
      <td class="num">${e.edge == null ? "-" : Number(e.edge).toFixed(4)}</td>
      <td><span class="badge ${e.status === "open" ? "amber" : "gain"}">${e.status}</span></td>
      <td class="num">${e.net_ret == null ? "-" : U.pct(e.net_ret)}</td>
    </tr>`).join("") || '<tr><td colspan="7" class="mute">Belum ada posisi tercatat.</td></tr>';
  }

  window.HKViewsAnalysis = { renderMultiTab, renderPerfTab };
})();
