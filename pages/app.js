(function () {
  "use strict";

  const U = window.HKUtils;
  const OV = window.HKViewsOverview;
  const AN = window.HKViewsAnalysis;

  let DATA = null;
  let CANDLES = {};
  let POOL = { byStrat: {}, all: [], uniqueCount: 0 };

  const state = {
    tab: "screener",
    heroKey: "bsjp_idx_c2c_top1",
    scrStrat: "all",
    scrQuery: "",
    scrEdge: "-1",
    scrTier: "all",
    scrAfford: false,
    scrDedup: false,
    scrSort: "edge",
    scrSortDir: "desc",
    scrCap: 3000000,
    monthRule: "top3_all",
    strat: "bsjp_idx_09",
    symbol: "",
    tf: "1d",
    mode: "auto",
    entry: 0,
    sl: 0,
    tp1: 0,
    tp2: 0,
    cap: 3000000,
    buyFee: 0.15,
    sellFee: 0.25,
    railQuery: "",
  };

  function currentPick() {
    const rows = POOL.byStrat[state.strat] || [];
    return rows.find(r => r.symbol === state.symbol) || rows[0] || null;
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

  function selectSymbol(strat, sym, goChart) {
    state.strat = strat;
    document.getElementById("chart-strat").value = strat;
    const rows = POOL.byStrat[strat] || [];
    const pick = rows.find(r => r.symbol === sym) || rows[0];
    if (!pick) return;
    state.symbol = pick.symbol;
    const tp = pick.trade_plan || {};
    state.entry = tp.entry_at || U.roundTick(pick.ref_price, "nearest");
    state.sl = tp.stop_loss || U.roundTick(state.entry * 0.97, "down");
    state.tp1 = tp.tp1 || U.roundTick(state.entry * 1.045, "up");
    state.tp2 = tp.tp2 || U.roundTick(state.entry * 1.075, "up");
    syncInputs();
    if (goChart) {
      switchTab("chart");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else {
      renderChartView();
    }
  }

  function renderChartView() {
    const pick = currentPick();
    const sym = state.symbol || (pick ? pick.symbol : "");
    const m = U.calcPlan(state.entry, state.sl, state.tp1, state.tp2, state.cap, state.buyFee, state.sellFee);
    const rows = POOL.byStrat[state.strat] || [];

    document.getElementById("sym-banner").innerHTML = pick ? `
      <span class="sym-banner-code">${sym}</span>
      <span class="sym-banner-px">Rp ${U.pxFmt(pick.ref_price)}</span>
      <span class="badge ${pick.tier.cls}">${pick.tier.label}</span>
      <span class="badge gain no-dot">P_up ${(pick.p_up * 100).toFixed(1)}%</span>
      <span class="badge loss no-dot">P_dn ${(pick.p_dn * 100).toFixed(1)}%</span>
      <span class="badge ${pick.edge >= 0.1 ? "gain" : "amber"} no-dot">Edge ${pick.edge >= 0 ? "+" : ""}${pick.edge.toFixed(4)}</span>
      <span class="mute" style="font-size:11.5px">Tgl ${pick.date}${pick.ref_value_idr > 0 ? " | Val " + (pick.ref_value_idr / 1e9).toFixed(2) + "M" : ""} | ATR-14: ${(pick.trade_plan || {}).atr_14 ?? "-"}</span>
    ` : '<span class="mute">Pilih emiten untuk melihat chart</span>';

    const tvLink = document.getElementById("tv-ext-link");
    tvLink.href = `https://www.tradingview.com/chart/?symbol=IDX%3A${encodeURIComponent(sym)}`;
    tvLink.textContent = `Buka IDX:${sym}`;

    const cObj = CANDLES[sym] || { "1d": [], "1h": [] };
    window.HKChart.render({
      mode: state.mode,
      bars: cObj[state.tf] || [],
      symbol: sym,
      tf: state.tf,
      levels: { entry: m.entry, bep: m.bep, sl: m.sl, tp1: m.tp1, tp2: m.tp2 },
    });

    document.getElementById("legend-row").innerHTML = `
      <span class="lg mono"><i class="dot" style="background:var(--gain-hi)"></i>TP2 ${U.pxFmt(m.tp2)} (${U.pct(m.tp2Net)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--gain)"></i>TP1 ${U.pxFmt(m.tp1)} (${U.pct(m.tp1Net)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--amber)"></i>BEP ${U.pxFmt(m.bep)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--accent)"></i>ENTRY ${U.pxFmt(m.entry)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--loss)"></i>SL ${U.pxFmt(m.sl)} (${U.pct(m.slNet)})</span>
      <span class="lg mono mute">Tick ${m.tick} | ARB ${U.pxFmt(m.arb)} - ARA ${U.pxFmt(m.ara)}</span>
    `;

    const riskSpan = Math.max(0.1, Math.abs(m.slNet * 100));
    const r1Span = Math.max(0, m.tp1Net * 100);
    const r2Span = Math.max(0, (m.tp2Net - m.tp1Net) * 100);
    const totalSpan = Math.max(1, riskSpan + r1Span + r2Span);
    document.getElementById("rr-meter").innerHTML = `
      <div class="rr-meter-labels">
        <span class="loss">Risk ${U.pct(m.slNet)}</span>
        <span class="accent mono">R:R 1:${m.rr1.toFixed(2)} / 1:${m.rr2.toFixed(2)}</span>
        <span class="gain">TP2 ${U.pct(m.tp2Net)}</span>
      </div>
      <div class="rr-bar">
        <div class="rr-sl" style="width:${((riskSpan / totalSpan) * 100).toFixed(1)}%"></div>
        <div class="rr-tp1" style="width:${((r1Span / totalSpan) * 100).toFixed(1)}%"></div>
        <div class="rr-tp2" style="width:${((r2Span / totalSpan) * 100).toFixed(1)}%"></div>
      </div>
    `;

    document.getElementById("calc-summary").innerHTML = `
      <div class="kv"><span class="k">Alokasi Lot / Lbr</span><span class="mono"><b>${m.lots} lot</b> (${m.shares.toLocaleString("id-ID")} lbr)</span></div>
      <div class="kv"><span class="k">Biaya Beli / Sisa</span><span class="mono">${U.rp(m.cost)} / ${U.rp(m.leftover)}</span></div>
      <div class="kv"><span class="k">BEP (+fee RT)</span><span class="mono amber">Rp ${U.pxFmt(m.bep)}</span></div>
      <div class="kv"><span class="k">Risiko @ SL</span><span class="mono loss"><b>${U.rpSigned(m.slPnl)}</b> (${U.pct(m.slNet)})</span></div>
      <div class="kv"><span class="k">Potensi @ TP1</span><span class="mono gain"><b>${U.rpSigned(m.tp1Pnl)}</b> (${U.pct(m.tp1Net)})</span></div>
      <div class="kv"><span class="k">Potensi @ TP2</span><span class="mono gain"><b>${U.rpSigned(m.tp2Pnl)}</b> (${U.pct(m.tp2Net)})</span></div>
      <div class="kv"><span class="k">Tick / ARB - ARA</span><span class="mono">${m.tick} | ${U.pxFmt(m.arb)} - ${U.pxFmt(m.ara)}</span></div>
    `;

    const rq = state.railQuery.trim().toUpperCase();
    const filtered = rows.filter(r => !rq || r.symbol.includes(rq));
    document.getElementById("rail-title").textContent = `${U.STRAT_META[state.strat].name} (${filtered.length}/${rows.length})`;
    document.getElementById("rail-tbody").innerHTML = filtered.map(r => {
      const tp = r.trade_plan || {};
      const rm = U.calcPlan(tp.entry_at || r.ref_price, tp.stop_loss, tp.tp1, tp.tp2, state.cap, state.buyFee, state.sellFee);
      return `<tr class="click-row ${r.symbol === sym ? "sel-row" : ""}" data-sym="${r.symbol}">
        <td><b>${r.symbol}</b></td>
        <td class="num">${U.pxFmt(rm.entry)}</td>
        <td class="num gain">${U.pct(rm.tp1Net)}</td>
        <td class="num accent">1:${rm.rr1.toFixed(1)}</td>
        <td class="num">${r.edge >= 0 ? "+" : ""}${r.edge.toFixed(3)}</td>
      </tr>`;
    }).join("");
    document.querySelectorAll("#rail-tbody tr").forEach(tr => {
      tr.addEventListener("click", () => selectSymbol(state.strat, tr.dataset.sym, false));
    });
  }

  function switchTab(t) {
    state.tab = t;
    document.querySelectorAll(".nav-tab").forEach(b => {
      const on = b.dataset.tab === t;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    ["screener", "chart", "multi", "perf"].forEach(id => {
      document.getElementById("tab-" + id).classList.toggle("hidden", id !== t);
    });
    if (t === "chart") setTimeout(() => { renderChartView(); window.HKChart.resize(); }, 30);
    if (t === "screener") setTimeout(() => OV.renderOverviewCharts(DATA, state.monthRule), 30);
    if (t === "multi") setTimeout(() => AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)), 30);
    if (t === "perf") AN.renderPerfTab(DATA);
  }

  function exportCsv() {
    const rows = window.__HK_LAST_SCR_ROWS__ || [];
    const headers = ["symbol", "strategy", "status", "date", "entry", "sl", "sl_net_pct", "tp1", "tp1_net_pct", "tp2", "tp2_net_pct", "lots", "potensi_tp1_idr", "risiko_sl_idr", "rr_net_tp1", "p_up", "p_dn", "edge"];
    const dataRows = rows.map(({ r, m }) => [
      r.symbol, r.strategy, r.tier.label, r.date, m.entry, m.sl, (m.slNet * 100).toFixed(2),
      m.tp1, (m.tp1Net * 100).toFixed(2), m.tp2, (m.tp2Net * 100).toFixed(2),
      m.lots, Math.round(m.tp1Pnl), Math.round(m.slPnl), m.rr1.toFixed(2), r.p_up, r.p_dn, r.edge,
    ]);
    U.downloadCsv(`hajarkanan_screener_${state.scrStrat}.csv`, headers, dataRows);
  }

  function selectHero(heroKey, strat) {
    state.heroKey = heroKey;
    if (strat) state.scrStrat = strat;
    OV.renderHero(DATA, POOL, state, selectHero);
    OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
  }

  function bindEvents() {
    document.querySelectorAll(".nav-tab").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.tab)));

    document.getElementById("theme-btn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      document.getElementById("theme-btn").textContent = next === "light" ? "Tema Gelap" : "Tema Terang";
      OV.renderHero(DATA, POOL, state, selectHero);
      if (state.tab === "screener") OV.renderOverviewCharts(DATA, state.monthRule);
      if (state.tab === "chart") renderChartView();
      if (state.tab === "multi") AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true));
    });

    document.querySelectorAll("#hero-series-pills .pill").forEach(b => {
      b.addEventListener("click", () => selectHero(b.dataset.hero, null));
    });

    document.getElementById("scr-cap").value = state.scrCap;
    document.getElementById("scr-cap").addEventListener("input", e => {
      const v = parseFloat(e.target.value);
      if (Number.isFinite(v) && v >= 10000) {
        state.scrCap = v;
        OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
      }
    });
    document.getElementById("scr-q").addEventListener("input", e => {
      state.scrQuery = e.target.value;
      OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("scr-edge").addEventListener("change", e => {
      state.scrEdge = e.target.value;
      OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("scr-tier").addEventListener("change", e => {
      state.scrTier = e.target.value;
      OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("scr-afford").addEventListener("click", e => {
      state.scrAfford = !state.scrAfford;
      e.currentTarget.classList.toggle("active", state.scrAfford);
      e.currentTarget.setAttribute("aria-pressed", String(state.scrAfford));
      OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("scr-dedup").addEventListener("click", e => {
      state.scrDedup = !state.scrDedup;
      e.currentTarget.classList.toggle("active", state.scrDedup);
      e.currentTarget.setAttribute("aria-pressed", String(state.scrDedup));
      OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("scr-expand").addEventListener("click", e => {
      const wrap = document.getElementById("scr-table-wrap");
      const open = wrap.classList.toggle("expanded");
      e.currentTarget.classList.toggle("active", open);
      e.currentTarget.setAttribute("aria-pressed", String(open));
      e.currentTarget.textContent = open ? "Ringkas Tinggi" : "Buka Semua Baris";
    });
    document.getElementById("scr-csv").addEventListener("click", exportCsv);
    document.querySelectorAll("#scr-thead-row th.sortable").forEach(th => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (state.scrSort === key) state.scrSortDir = state.scrSortDir === "desc" ? "asc" : "desc";
        else { state.scrSort = key; state.scrSortDir = key === "symbol" ? "asc" : "desc"; }
        OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
      });
    });
    document.getElementById("ov-month-rule").addEventListener("change", e => {
      state.monthRule = e.target.value;
      OV.renderOverviewCharts(DATA, state.monthRule);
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
    document.querySelectorAll("[data-cap]").forEach(b => b.addEventListener("click", () => {
      state.cap = Number(b.dataset.cap);
      syncInputs();
      renderChartView();
    }));
    const bindNum = (id, key) => document.getElementById(id).addEventListener("input", e => {
      const v = parseFloat(e.target.value);
      if (Number.isFinite(v) && v >= 0) { state[key] = v; renderChartView(); }
    });
    bindNum("inp-cap", "cap"); bindNum("inp-entry", "entry"); bindNum("inp-sl", "sl");
    bindNum("inp-tp1", "tp1"); bindNum("inp-tp2", "tp2"); bindNum("inp-bfee", "buyFee"); bindNum("inp-sfee", "sellFee");
    document.getElementById("reset-atr").addEventListener("click", () => selectSymbol(state.strat, state.symbol, false));
    document.getElementById("copy-plan").addEventListener("click", e => {
      const m = U.calcPlan(state.entry, state.sl, state.tp1, state.tp2, state.cap, state.buyFee, state.sellFee);
      const txt = `${state.symbol} (${U.STRAT_META[state.strat].name}) | Modal ${U.rp(state.cap)} (${m.lots} lot)\nEntry: ${U.pxFmt(m.entry)} | BEP: ${U.pxFmt(m.bep)} | SL: ${U.pxFmt(m.sl)} (${U.rpSigned(m.slPnl)}, ${U.pct(m.slNet)})\nTP1: ${U.pxFmt(m.tp1)} (${U.rpSigned(m.tp1Pnl)}, ${U.pct(m.tp1Net)}) | TP2: ${U.pxFmt(m.tp2)} (${U.rpSigned(m.tp2Pnl)}, ${U.pct(m.tp2Net)}) | R:R 1:${m.rr1.toFixed(2)}`;
      U.copyText(txt, e.currentTarget);
    });
    document.getElementById("rail-q").addEventListener("input", e => {
      state.railQuery = e.target.value;
      renderChartView();
    });

    document.getElementById("multi-strat").addEventListener("change", () => {
      document.getElementById("multi-basket").innerHTML = "";
      AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true));
    });
    document.getElementById("multi-basket").addEventListener("change", () => AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)));
    document.getElementById("plan-sel").addEventListener("change", () => AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)));
    document.getElementById("perf-filter").addEventListener("change", () => AN.renderPerfTab(DATA));

    window.addEventListener("resize", () => {
      OV.renderHero(DATA, POOL, state, selectHero);
      if (state.tab === "screener") OV.renderOverviewCharts(DATA, state.monthRule);
      if (state.tab === "chart") window.HKChart.resize();
      if (state.tab === "multi") AN.renderMultiTab(DATA, state, (s, sym) => selectSymbol(s, sym, true));
    });

    window.addEventListener("keydown", e => {
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") {
        if (e.key === "Escape") { e.target.blur(); }
        return;
      }
      if (e.key === "/") {
        e.preventDefault();
        const tgt = state.tab === "chart" ? "rail-q" : "scr-q";
        if (state.tab !== "screener" && state.tab !== "chart") switchTab("screener");
        setTimeout(() => { const el = document.getElementById(tgt); if (el) el.focus(); }, 20);
      } else if (e.key === "1") switchTab("screener");
      else if (e.key === "2") switchTab("chart");
      else if (e.key === "3") switchTab("multi");
      else if (e.key === "4") switchTab("perf");
      else if (e.key === "Escape") {
        state.scrQuery = ""; state.scrEdge = "-1"; state.scrTier = "all"; state.scrAfford = false; state.scrDedup = false;
        document.getElementById("scr-q").value = "";
        document.getElementById("scr-edge").value = "-1";
        document.getElementById("scr-tier").value = "all";
        document.getElementById("scr-afford").classList.remove("active");
        document.getElementById("scr-dedup").classList.remove("active");
        OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
      }
    });
  }

  function boot() {
    POOL = U.buildMergedPool(DATA);
    document.getElementById("ver-badge").textContent = `v${DATA.version || "0.1.0"}`;
    const dt = (DATA.generated_at || "").replace("T", " ").replace("Z", " UTC");
    document.getElementById("subhdr").textContent = `Update ${dt} | bars_daily ${DATA.bars_daily_max || "-"} | ${POOL.uniqueCount} emiten live (${POOL.all.length} sinyal) | Universe 225 BEI`;
    const rdy = !!((DATA.ledger || {}).summary || {}).ready_for_live;
    document.getElementById("badges").innerHTML = `
      <span class="badge gain">FCA +/-10% Filtered</span>
      <span class="badge accent" id="chart-engine-badge">TV Lightweight</span>
      <span class="badge ${rdy ? "gain" : "loss"}">Live Ready: ${rdy ? "Ya" : "Belum"}</span>
    `;
    document.getElementById("scr-pool-note").innerHTML = `<b>Catatan cakupan data:</b> Data statis saat ini menggabungkan semua kandidat unik yang tersedia di <code>data.json</code> (<b>${POOL.uniqueCount} emiten unik / ${POOL.all.length} sinyal</b>: BSJP 09: ${POOL.byStrat.bsjp_idx_09.length}, BSJP C2C: ${POOL.byStrat.bsjp_idx_c2c.length}, BPJS 16: ${POOL.byStrat.bpjs_clean_16.length}). Model ONNX BSJP/BPJS belum tersedia di repo ini sehingga skor sisa universe 225 belum bisa dihitung ulang; <code>run_bsjp_bpjs_daily.py</code> sudah diperbarui agar ekspor berikutnya tidak lagi dipotong 10 emiten. Nilai <b>Potensi TP1/TP2</b> &amp; <b>Risiko SL</b> memakai template <b>ATR-14 (ASSUMED)</b> setelah fee BEI 0,40% RT.`;
    bindEvents();
    selectSymbol("bsjp_idx_09", "", false);
    OV.renderHero(DATA, POOL, state, selectHero);
    OV.renderScreener(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    OV.renderOverviewCharts(DATA, state.monthRule);
    AN.renderPerfTab(DATA);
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
