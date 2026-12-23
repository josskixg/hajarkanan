(function () {
  "use strict";

  const rp = n => "Rp " + Math.round(n || 0).toLocaleString("id-ID");
  const pxFmt = n => Number.isFinite(n) ? Math.round(n).toLocaleString("id-ID") : "-";
  const pct = (v, mult = 100) => v == null ? "-" : ((v * mult) >= 0 ? "+" : "") + (v * mult).toFixed(2) + "%";

  function tickSize(p) {
    if (p < 200) return 1;
    if (p < 500) return 2;
    if (p < 2000) return 5;
    if (p < 5000) return 10;
    return 25;
  }

  function roundTick(p, mode) {
    if (!Number.isFinite(p) || p <= 0) return 1;
    const t = tickSize(p);
    let r = mode === "down" ? Math.floor(p / t + 1e-9) * t : mode === "up" ? Math.ceil(p / t - 1e-9) * t : Math.round(p / t) * t;
    if (r <= 0) return 1;
    const nt = tickSize(r);
    if (r % nt !== 0) r = mode === "down" ? Math.floor(r / nt) * nt : mode === "up" ? Math.ceil(r / nt) * nt : Math.round(r / nt) * nt;
    return r;
  }

  function araArb(prev) {
    const band = prev <= 200 ? 0.35 : prev <= 5000 ? 0.25 : 0.20;
    return [roundTick(Math.max(1, prev * (1 - band)), "up"), roundTick(prev * (1 + band), "down")];
  }

  let DATA = null, CANDLES = {};
  let state = { strat: "bsjp_idx_09", symbol: "", tf: "1d", mode: "auto", entry: 0, sl: 0, tp1: 0, tp2: 0, cap: 3000000, buyFee: 0.15, sellFee: 0.25, overridePick: null };

  function currentPick() {
    if (state.overridePick && state.overridePick.symbol === state.symbol) return state.overridePick;
    const rows = ((DATA.picks || {})[state.strat]) || [];
    return rows.find(r => r.symbol === state.symbol) || rows[0] || null;
  }

  function selectSymbol(strat, sym, switchTabChart, customPick) {
    state.strat = strat;
    document.getElementById("chart-strat").value = strat;
    const rows = ((DATA.picks || {})[strat]) || [];
    const pick = customPick || rows.find(r => r.symbol === sym) || rows[0];
    if (!pick) return;
    state.overridePick = customPick || null;
    state.symbol = pick.symbol;
    const tp = pick.trade_plan || {};
    state.entry = tp.entry_at || roundTick(pick.ref_price, "nearest");
    state.sl = tp.stop_loss || roundTick(state.entry * 0.97, "down");
    state.tp1 = tp.tp1 || roundTick(state.entry * 1.045, "up");
    state.tp2 = tp.tp2 || roundTick(state.entry * 1.075, "up");
    syncInputs();
    renderChartView();
    if (switchTabChart) switchTab("chart");
  }

  function syncInputs() {
    document.getElementById("inp-cap").value = state.cap;
    document.getElementById("inp-entry").value = state.entry;
    document.getElementById("inp-sl").value = state.sl;
    document.getElementById("inp-tp1").value = state.tp1;
    document.getElementById("inp-tp2").value = state.tp2;
    document.getElementById("inp-bfee").value = state.buyFee;
    document.getElementById("inp-sfee").value = state.sellFee;
  }

  function computeMetrics() {
    const bf = Math.max(0, state.buyFee / 100);
    const sf = Math.max(0, state.sellFee / 100);
    const entry = Math.max(1, state.entry);
    const bep = roundTick((entry * (1 + bf)) / Math.max(1e-6, 1 - sf), "up");
    const [arb, ara] = araArb(entry);
    const lotCost = entry * 100 * (1 + bf);
    const lots = lotCost > 0 ? Math.floor(state.cap / lotCost) : 0;
    const shares = lots * 100;
    const cost = shares * entry * (1 + bf);
    const leftover = state.cap - cost;
    const pnl = px => shares * px * (1 - sf) - cost;
    const netRet = px => ((px * (1 - sf)) / (entry * (1 + bf))) - 1;
    const rSl = netRet(state.sl), rTp1 = netRet(state.tp1), rTp2 = netRet(state.tp2);
    const denom = Math.abs(Math.min(-1e-6, rSl));
    return {
      entry, bep, arb, ara, tick: tickSize(entry), lots, shares, cost, leftover,
      slPnl: pnl(state.sl), tp1Pnl: pnl(state.tp1), tp2Pnl: pnl(state.tp2),
      slNet: rSl, tp1Net: rTp1, tp2Net: rTp2,
      rr1: rTp1 > 0 ? (rTp1 / denom) : 0, rr2: rTp2 > 0 ? (rTp2 / denom) : 0,
    };
  }

  function renderChartView() {
    const pick = currentPick();
    const sym = state.symbol || (pick ? pick.symbol : "");
    const m = computeMetrics();
    const rows = ((DATA.picks || {})[state.strat]) || [];

    document.getElementById("sym-banner").innerHTML = pick ? `
      <span class="sym-code">${sym}</span>
      <span class="sym-px mono">Rp ${pxFmt(pick.ref_price)}</span>
      <span class="badge ok">P_up ${(pick.p_up * 100).toFixed(1)}%</span>
      <span class="badge bad">P_dn ${(pick.p_dn * 100).toFixed(1)}%</span>
      <span class="badge ${pick.edge >= 0.2 ? "ok" : "warn"}">Edge ${pick.edge >= 0 ? "+" : ""}${pick.edge.toFixed(4)}</span>
      <span class="badge">${pick.is_fca_causal ? "FCA BLOCKED" : "Reguler OK"}</span>
      <span class="muted">Tanggal sinyal: ${pick.date} | Val: ${(pick.ref_value_idr / 1e9).toFixed(2)}B | ATR-14: ${(pick.trade_plan || {}).atr_14 ?? "-"}</span>
    ` : '<span class="muted">Pilih emiten untuk melihat chart</span>';

    const tvLink = document.getElementById("tv-ext-link");
    tvLink.href = `https://www.tradingview.com/chart/?symbol=IDX%3A${encodeURIComponent(sym)}`;
    tvLink.textContent = `Buka IDX:${sym} di TV`;

    const cObj = CANDLES[sym] || { "1d": [], "1h": [] };
    const bars = cObj[state.tf] || [];
    window.HKChart.render({
      mode: state.mode, bars, symbol: sym, tf: state.tf,
      levels: { entry: m.entry, bep: m.bep, sl: state.sl, tp1: state.tp1, tp2: state.tp2 },
    });

    document.getElementById("legend-row").innerHTML = `
      <span class="lg mono"><i class="dot" style="background:var(--ok-hi)"></i>TP2 ${pxFmt(state.tp2)} (${pct(m.tp2Net, 100)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--ok)"></i>TP1 ${pxFmt(state.tp1)} (${pct(m.tp1Net, 100)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--warn)"></i>BEP ${pxFmt(m.bep)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--blue)"></i>ENTRY ${pxFmt(m.entry)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--bad)"></i>SL ${pxFmt(state.sl)} (${pct(m.slNet, 100)})</span>
      <span class="lg mono muted">Tick: ${m.tick} | ARB ${pxFmt(m.arb)} - ARA ${pxFmt(m.ara)}</span>
    `;

    document.getElementById("calc-summary").innerHTML = `
      <div class="kv"><span class="k">Lot / Lembar</span><span class="mono"><b>${m.lots} lot</b> (${m.shares.toLocaleString("id-ID")} lbr)</span></div>
      <div class="kv"><span class="k">Biaya Beli / Sisa</span><span class="mono">${rp(m.cost)} / ${rp(m.leftover)}</span></div>
      <div class="kv"><span class="k">BEP (+fee RT)</span><span class="mono warn">Rp ${pxFmt(m.bep)}</span></div>
      <div class="kv"><span class="k">Risk @ SL</span><span class="mono bad">${rp(m.slPnl)} (${pct(m.slNet, 100)})</span></div>
      <div class="kv"><span class="k">Target @ TP1</span><span class="mono ok">${rp(m.tp1Pnl)} (${pct(m.tp1Net, 100)})</span></div>
      <div class="kv"><span class="k">Target @ TP2</span><span class="mono ok">${rp(m.tp2Pnl)} (${pct(m.tp2Net, 100)})</span></div>
      <div class="kv"><span class="k">R:R Net (TP1 / TP2)</span><span class="mono blue"><b>1:${m.rr1.toFixed(2)}</b> / 1:${m.rr2.toFixed(2)}</span></div>
      <div class="kv"><span class="k">Batas BEI (ARB/ARA)</span><span class="mono">${pxFmt(m.arb)} / ${pxFmt(m.ara)}</span></div>
    `;

    document.getElementById("rail-tbody").innerHTML = rows.map(r => {
      const tp = r.trade_plan || {};
      return `<tr class="click-row ${r.symbol === sym ? "sel-row" : ""}" data-sym="${r.symbol}">
        <td><b>${r.symbol}</b></td>
        <td class="num">${pxFmt(tp.entry_at || r.ref_price)}</td>
        <td class="num bad">${pxFmt(tp.stop_loss)}</td>
        <td class="num ok">${pxFmt(tp.tp1)}</td>
        <td class="num">${r.edge >= 0 ? "+" : ""}${r.edge.toFixed(3)}</td>
      </tr>`;
    }).join("");
    document.querySelectorAll("#rail-tbody tr").forEach(tr => tr.addEventListener("click", () => selectSymbol(state.strat, tr.dataset.sym, false)));
  }

  function renderMultiTab() {
    const ms = document.getElementById("multi-strat").value;
    const grid = (((DATA.sim_3m_multi || {}).results) || {})[ms] || {};
    const order = ["k1", "k3", "k5", "k10", "k15", "k20", "k30", "all_e05", "all_e10", "all_pos"];
    document.getElementById("multi-tbody").innerHTML = order.filter(k => grid[k]).map(k => {
      const r4 = grid[k].rolling_04, r6 = grid[k].rolling_06;
      return `<tr>
        <td><b>${k}</b></td>
        <td class="num">${r4.avg_emiten_per_day}</td>
        <td class="num">${r4.unique_emiten}</td>
        <td class="num">${r4.trades_filled}</td>
        <td class="num">${r4.win_rate_pct ?? "-"}%</td>
        <td class="num bad">${r4.max_dd_pct}%</td>
        <td class="num ${r4.return_pct >= 0 ? "ok" : "bad"}">${rp(r4.end_equity_idr)} (${r4.return_pct >= 0 ? "+" : ""}${r4.return_pct}%)</td>
        <td class="num ${r6.return_pct >= 0 ? "ok" : "bad"}">${r6.return_pct >= 0 ? "+" : ""}${r6.return_pct}%</td>
      </tr>`;
    }).join("");

    const liveStrat = (((DATA.sim_3m_multi || {}).live_2026_12_21) || {})[ms] || {};
    const bkSel = document.getElementById("multi-basket");
    const keys = Object.keys(liveStrat);
    if (!keys.includes(bkSel.value)) bkSel.innerHTML = keys.map(k => `<option value="${k}">${k}</option>`).join("");
    const bk = liveStrat[bkSel.value] || { orders: [] };
    document.getElementById("basket-meta").textContent = `${bk.n_emiten || 0} emiten | Dipakai ${rp(bk.used_idr)} | Sisa ${rp(bk.leftover_idr)} | Skip ${bk.skipped || 0}`;
    document.getElementById("basket-tbody").innerHTML = (bk.orders || []).map(o => `<tr class="click-row" data-sym="${o.symbol}">
      <td><b>${o.symbol}</b></td><td class="num">${o.lots}</td>
      <td class="num">${pxFmt(o.entry_at || o.price)}</td>
      <td class="num bad">${pxFmt(o.stop_loss)}</td>
      <td class="num ok">${pxFmt(o.tp1)}</td>
      <td class="num ok">${pxFmt(o.tp2)}</td>
      <td class="num">${rp(o.total_cost_idr)}</td>
      <td class="num">${o.edge >= 0 ? "+" : ""}${Number(o.edge).toFixed(3)}</td>
    </tr>`).join("");
    document.querySelectorAll("#basket-tbody tr").forEach(tr => tr.addEventListener("click", () => {
      const sym = tr.dataset.sym;
      const ord = (bk.orders || []).find(o => o.symbol === sym);
      if (!ord) return;
      const inTop = ((DATA.picks || {})[ms] || []).find(r => r.symbol === sym);
      if (inTop) {
        selectSymbol(ms, sym, true);
      } else {
        const atrInfo = ((DATA.atr_map || {})[sym]) || {};
        selectSymbol(ms, sym, true, {
          symbol: sym, date: ((DATA.meta || {})[ms] || {}).live_date || "-",
          ref_price: ord.price, ref_value_idr: 0,
          p_up: ord.p_up || 0, p_dn: ord.p_dn || 0, edge: ord.edge || 0,
          is_fca_causal: false,
          trade_plan: { entry_at: ord.entry_at || ord.price, stop_loss: ord.stop_loss, tp1: ord.tp1, tp2: ord.tp2, atr_14: atrInfo.atr_14 ?? null },
        });
      }
    }));

    const plans = (DATA.sim_3m || {}).plans || {};
    const psel = document.getElementById("plan-sel");
    if (!psel.options.length) psel.innerHTML = Object.keys(plans).map(k => `<option value="${k}">${plans[k].title}</option>`).join("");
    const p = plans[psel.value];
    if (p) {
      const r = p.rolling_04;
      document.getElementById("plan-summary").textContent = `Rolling 0.40%: ${rp(r.start_capital_idr)} -> ${rp(r.end_equity_idr)} (${r.return_pct >= 0 ? "+" : ""}${r.return_pct.toFixed(2)}%) | Win ${r.win_rate_pct ?? "-"}% (${r.trades_won}/${r.trades_filled})`;
      document.getElementById("plan-tbody").innerHTML = r.daily_log.map(d => {
        const txt = d.orders.length ? d.orders.map(o => o.lots > 0 ? `${o.symbol}(${o.lots}l@${o.price})` : `${o.symbol}(skip)`).join(", ") : "cash";
        return `<tr><td>${d.date}</td><td>${txt}</td><td class="num">${rp(d.used_idr)}</td><td class="num ${d.pnl_idr >= 0 ? "ok" : "bad"}">${rp(d.pnl_idr)}</td><td class="num">${rp(d.end_equity_idr)}</td></tr>`;
      }).join("");
    }
    document.getElementById("t2-note").textContent = (DATA.sim_3m || {}).t2_note || "";
  }

  function renderLiveTab() {
    const st = document.getElementById("live-st").value;
    const q = document.getElementById("live-q").value.trim().toUpperCase();
    const meta = (DATA.meta || {})[st] || {};
    document.getElementById("live-meta").textContent = `Date: ${meta.live_date || "-"} | FCA blocked: ${meta.fca_blocked ?? 0} | Actionable: ${meta.actionable ?? 0}`;
    const rows = ((DATA.picks || {})[st] || []).filter(r => !q || r.symbol.includes(q));
    document.getElementById("live-tbody").innerHTML = rows.map((r, i) => {
      const tp = r.trade_plan || {};
      return `<tr class="click-row" data-sym="${r.symbol}">
        <td>${i + 1}</td><td><b>${r.symbol}</b></td>
        <td class="num">${pxFmt(tp.entry_at || r.ref_price)}</td>
        <td class="num bad">${pxFmt(tp.stop_loss)}</td>
        <td class="num ok">${pxFmt(tp.tp1)}</td>
        <td class="num ok">${pxFmt(tp.tp2)}</td>
        <td class="num blue">1:${tp.rr_net_tp1 ?? "-"}</td>
        <td class="num">${(r.p_up * 100).toFixed(1)}%</td>
        <td class="num">${(r.p_dn * 100).toFixed(1)}%</td>
        <td class="num ${r.edge >= 0.2 ? "ok" : ""}">${r.edge >= 0 ? "+" : ""}${r.edge.toFixed(4)}</td>
      </tr>`;
    }).join("");
    document.querySelectorAll("#live-tbody tr").forEach(tr => tr.addEventListener("click", () => selectSymbol(st, tr.dataset.sym, true)));
  }

  function renderPerfTab() {
    const pairs = [["bsjp_idx_09", "top3_edge_020"], ["bsjp_idx_09", "top2_all_days"], ["bsjp_idx_c2c", "top1_all_days"], ["bsjp_idx_c2c", "top3_all_days"], ["bpjs_clean_16", "top2_all_days"], ["bpjs_clean_16", "top3_edge_025"]];
    document.getElementById("perf-tbody").innerHTML = pairs.map(([s, r]) => {
      const obj = (DATA.strategies || {})[s];
      if (!obj) return "";
      const ev = obj.daily_eval[r] || {};
      const nov = (((obj.monthly_2026 || {})["2026-11"] || {}).top3_all || {}).cum_04;
      return `<tr><td><b>${s}</b></td><td>${r}</td><td class="num">${ev.avg_trades_mo ?? "-"}</td><td class="num">${obj.classification.up_auc}/${obj.classification.dn_auc}</td><td class="num ${(ev.ev_04 || 0) >= 0 ? "ok" : "bad"}">${pct(ev.ev_04)}</td><td class="num">${ev.pf_04 ?? "-"}</td><td class="num ${(ev.ev_06 || 0) >= 0 ? "ok" : "bad"}">${pct(ev.ev_06)}</td><td class="num">${nov == null ? "-" : pct(nov)}</td></tr>`;
    }).join("");
    const s = (DATA.ledger || {}).summary || {};
    document.getElementById("led-summary").textContent = `Total: ${s.total_signals ?? 0} | Open: ${s.open_trades ?? 0} | Closed: ${s.closed_trades ?? 0} | PF: ${s.profit_factor ?? "-"} | dayWR: ${s.day_equal_win_rate == null ? "-" : pct(s.day_equal_win_rate)}`;
    document.getElementById("led-tbody").innerHTML = ((DATA.ledger || {}).entries || []).map(e => `<tr><td>${e.timeframe}</td><td>${e.signal_ts}</td><td><b>${e.symbol}</b></td><td class="num">${pxFmt(e.signal_price)}</td><td class="num">${e.edge == null ? "-" : Number(e.edge).toFixed(4)}</td><td>${e.status}</td><td class="num">${e.net_ret == null ? "-" : pct(e.net_ret)}</td></tr>`).join("") || '<tr><td colspan="7" class="muted">Belum ada posisi tercatat.</td></tr>';
  }

  function switchTab(t) {
    document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === t));
    document.querySelectorAll(".panel").forEach(p => p.classList.toggle("hidden", p.id !== "tab-" + t));
    if (t === "chart") setTimeout(() => window.HKChart.resize(), 40);
  }

  function bindEvents() {
    document.querySelectorAll(".tab").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    document.getElementById("theme-btn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      document.documentElement.setAttribute("data-theme", cur === "light" ? "dark" : "light");
      renderChartView();
    });
    document.getElementById("chart-strat").addEventListener("change", e => selectSymbol(e.target.value, "", false));
    document.querySelectorAll("[data-tf]").forEach(b => b.addEventListener("click", () => {
      state.tf = b.dataset.tf;
      document.querySelectorAll("[data-tf]").forEach(x => x.classList.toggle("active", x === b));
      renderChartView();
    }));
    document.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
      state.mode = b.dataset.mode;
      document.querySelectorAll("[data-mode]").forEach(x => x.classList.toggle("active", x === b));
      renderChartView();
    }));
    const bindNum = (id, key) => document.getElementById(id).addEventListener("input", e => {
      const v = parseFloat(e.target.value);
      if (Number.isFinite(v) && v >= 0) { state[key] = v; renderChartView(); }
    });
    bindNum("inp-cap", "cap"); bindNum("inp-entry", "entry"); bindNum("inp-sl", "sl");
    bindNum("inp-tp1", "tp1"); bindNum("inp-tp2", "tp2"); bindNum("inp-bfee", "buyFee"); bindNum("inp-sfee", "sellFee");
    document.getElementById("reset-atr").addEventListener("click", () => selectSymbol(state.strat, state.symbol, false));
    document.getElementById("multi-strat").addEventListener("change", () => { document.getElementById("multi-basket").innerHTML = ""; renderMultiTab(); });
    document.getElementById("multi-basket").addEventListener("change", renderMultiTab);
    document.getElementById("plan-sel").addEventListener("change", renderMultiTab);
    document.getElementById("live-st").addEventListener("change", renderLiveTab);
    document.getElementById("live-q").addEventListener("input", renderLiveTab);
  }

  function boot() {
    document.getElementById("ver-badge").textContent = `v${DATA.version || "0.1.0"}`;
    document.getElementById("subhdr").textContent = `Update: ${DATA.generated_at} | bars_daily max: ${DATA.bars_daily_max || "-"} | 225 emiten likuid BEI | Zero secret static GitHub Pages`;
    const rdy = !!((DATA.ledger || {}).summary || {}).ready_for_live;
    document.getElementById("badges").innerHTML = `
      <span class="badge ok">FCA +-10% Filtered</span>
      <span class="badge warn" id="chart-engine-badge">TradingView-Style Chart</span>
      <span class="badge ${rdy ? "ok" : "bad"}">ready_for_live: ${rdy}</span>
    `;
    bindEvents();
    selectSymbol("bsjp_idx_09", "", false);
    renderMultiTab(); renderLiveTab(); renderPerfTab();
  }

  if (window.__HK_INLINE_DATA__) {
    DATA = window.__HK_INLINE_DATA__;
    CANDLES = (window.__HK_INLINE_CANDLES__ || {}).symbols || {};
    boot();
  } else {
    Promise.all([
      fetch("./data.json").then(r => r.json()),
      fetch("./candles.json").then(r => r.json()).catch(() => ({ symbols: {} })),
    ]).then(([d, c]) => {
      DATA = d;
      CANDLES = (c && c.symbols) || {};
      boot();
    }).catch(err => {
      document.getElementById("subhdr").textContent = "Gagal memuat data.json: " + err;
    });
  }
})();
