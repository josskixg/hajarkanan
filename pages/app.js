(function () {
  "use strict";

  const U = window.HKUtils;
  const OV = window.HKViewsOverview;
  const AN = window.HKViewsAnalysis;

  let DATA = null;
  let CANDLES = {};
  let POOL = { byStrat: {}, all: [], uniqueCount: 0 };

  const state = {
    tab: "profit",
    heroPlan: "bsjp_idx_c2c_top1",
    scrStrat: "all",
    scrQuery: "",
    scrLevel: "all",
    scrAfford: false,
    scrDedup: false,
    scrSort: "edge",
    scrSortDir: "desc",
    scrCap: 3000000,
    strat: "bsjp_idx_c2c",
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
    if (goChart) { switchTab("chart"); window.scrollTo({ top: 0, behavior: "smooth" }); }
    else renderChartView();
  }

  function renderChartView() {
    const pick = currentPick();
    const sym = state.symbol || (pick ? pick.symbol : "");
    const m = U.calcPlan(state.entry, state.sl, state.tp1, state.tp2, state.cap, state.buyFee, state.sellFee);
    const rows = POOL.byStrat[state.strat] || [];

    document.getElementById("sym-head").innerHTML = pick ? `
      <span class="sym-head-code">${sym}</span>
      <span class="sym-head-px">Rp ${U.pxFmt(pick.ref_price)}</span>
      <span class="tag-plain ${pick.level.cls}">${pick.level.label}</span>
      <span class="mute" style="font-size:12px">Peluang naik ${(pick.p_up * 100).toFixed(0)}% | Peluang turun ${(pick.p_dn * 100).toFixed(0)}% | ${U.STRAT_META[state.strat].name}</span>
    ` : '<span class="mute">Pilih saham untuk melihat grafik.</span>';

    const tvLink = document.getElementById("tv-ext-link");
    tvLink.href = `https://www.tradingview.com/chart/?symbol=IDX%3A${encodeURIComponent(sym)}`;

    const cObj = CANDLES[sym] || { "1d": [], "1h": [] };
    window.HKChart.render({
      mode: state.mode, bars: cObj[state.tf] || [], symbol: sym, tf: state.tf,
      levels: { entry: m.entry, bep: m.bep, sl: m.sl, tp1: m.tp1, tp2: m.tp2 },
    });

    document.getElementById("legend-row").innerHTML = `
      <span class="lg mono"><i class="dot" style="background:var(--brand-emerald)"></i>Target 1: ${U.pxFmt(m.tp1)} (${U.pct(m.tp1Net)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--gain)"></i>Target 2: ${U.pxFmt(m.tp2)} (${U.pct(m.tp2Net)})</span>
      <span class="lg mono"><i class="dot" style="background:var(--warn)"></i>Impas: ${U.pxFmt(m.bep)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--accent-ink)"></i>Beli: ${U.pxFmt(m.entry)}</span>
      <span class="lg mono"><i class="dot" style="background:var(--loss)"></i>Batas Rugi: ${U.pxFmt(m.sl)} (${U.pct(m.slNet)})</span>
    `;

    const riskW = Math.max(0.2, Math.abs(m.slNet * 100));
    const gainW = Math.max(0.2, m.tp1Net * 100);
    const totW = riskW + gainW;
    document.getElementById("rr-box").innerHTML = `
      <div class="rr-labels">
        <span class="loss">Rugi ${U.pct(m.slNet)}</span>
        <span class="dim mono">Rasio 1 : ${m.rr1.toFixed(2).replace(".", ",")}</span>
        <span class="gain">Target 1 ${U.pct(m.tp1Net)}</span>
      </div>
      <div class="rr-bar">
        <div style="background:var(--loss);width:${((riskW / totW) * 100).toFixed(1)}%"></div>
        <div style="background:var(--gain);width:${((gainW / totW) * 100).toFixed(1)}%"></div>
      </div>
    `;

    document.getElementById("calc-summary").innerHTML = `
      <div class="kv"><span class="k">Jumlah yang bisa dibeli</span><span class="mono"><b>${m.lots} lot</b> (${m.shares.toLocaleString("id-ID")} lbr)</span></div>
      <div class="kv"><span class="k">Uang dipakai / sisa</span><span class="mono">${U.rp(m.cost)} / ${U.rp(m.leftover)}</span></div>
      <div class="kv"><span class="k">Harga impas (minimal)</span><span class="mono warn">Rp ${U.pxFmt(m.bep)}</span></div>
      <div class="kv"><span class="k">Kalau kena Batas Rugi</span><span class="mono loss"><b>${U.rpSigned(m.slPnl)}</b> (${U.pct(m.slNet)})</span></div>
      <div class="kv"><span class="k">Kalau kena Target 1</span><span class="mono gain"><b>${U.rpSigned(m.tp1Pnl)}</b> (${U.pct(m.tp1Net)})</span></div>
      <div class="kv"><span class="k">Kalau kena Target 2</span><span class="mono gain"><b>${U.rpSigned(m.tp2Pnl)}</b> (${U.pct(m.tp2Net)})</span></div>
      <div class="kv"><span class="k">Batas bawah / atas BEI</span><span class="mono">${U.pxFmt(m.arb)} - ${U.pxFmt(m.ara)}</span></div>
    `;

    const rq = state.railQuery.trim().toUpperCase();
    const list = rows.filter(r => !rq || r.symbol.includes(rq));
    document.getElementById("rail-title").textContent = `Daftar Saham (${list.length})`;
    document.getElementById("rail-tbody").innerHTML = list.map(r => {
      const tp = r.trade_plan || {};
      return `<tr class="click-row ${r.symbol === sym ? "sel-row" : ""}" data-sym="${r.symbol}">
        <td><b>${r.symbol}</b></td><td class="num">${U.pxFmt(tp.entry_at || r.ref_price)}</td>
        <td class="num gain">${U.pxFmt(tp.tp1)}</td><td class="num">${(r.p_up * 100).toFixed(0)}%</td>
      </tr>`;
    }).join("");
    document.querySelectorAll("#rail-tbody tr").forEach(tr => tr.addEventListener("click", () => selectSymbol(state.strat, tr.dataset.sym, false)));
  }

  function switchTab(t) {
    state.tab = t;
    document.querySelectorAll(".nav-tab").forEach(b => {
      const on = b.dataset.tab === t;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    ["profit", "stocks", "chart", "history"].forEach(id => {
      document.getElementById("tab-" + id).classList.toggle("hidden", id !== t);
    });
    if (t === "profit") setTimeout(() => OV.renderProfitTab(DATA, POOL, state, choosePlan, openStocksForStrat), 20);
    if (t === "stocks") OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    if (t === "chart") setTimeout(() => { renderChartView(); window.HKChart.resize(); }, 20);
    if (t === "history") setTimeout(() => AN.renderHistoryTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)), 20);
  }

  function choosePlan(key) {
    state.heroPlan = key;
    OV.renderProfitTab(DATA, POOL, state, choosePlan, openStocksForStrat);
  }

  function openStocksForStrat(strat) {
    state.scrStrat = strat;
    switchTab("stocks");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function exportCsv() {
    const rows = window.__HK_LAST_SCR_ROWS__ || [];
    U.downloadCsv(
      `hajarkanan_daftar_saham_${state.scrStrat}.csv`,
      ["kode", "cara_main", "peringkat", "harga_beli", "batas_rugi", "target_1", "target_2", "lot", "untung_tp1_rp", "rugi_sl_rp", "peluang_naik_pct"],
      rows.map(({ r, m }) => [r.symbol, U.STRAT_META[r.strategy].short, r.level.label, m.entry, m.sl, m.tp1, m.tp2, m.lots, Math.round(m.tp1Pnl), Math.round(m.slPnl), (r.p_up * 100).toFixed(1)])
    );
  }

  function bindEvents() {
    document.querySelectorAll(".nav-tab").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    document.getElementById("theme-btn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      document.getElementById("theme-btn").textContent = next === "dark" ? "Mode Terang" : "Mode Gelap";
      if (state.tab === "profit") OV.renderProfitTab(DATA, POOL, state, choosePlan, openStocksForStrat);
      if (state.tab === "chart") renderChartView();
      if (state.tab === "history") AN.renderHistoryTab(DATA, state, (s, sym) => selectSymbol(s, sym, true));
    });

    document.querySelectorAll("#hero-pickers button").forEach(b => b.addEventListener("click", () => choosePlan(b.dataset.plan)));

    document.getElementById("scr-cap").value = state.scrCap;
    document.getElementById("scr-cap").addEventListener("input", e => {
      const v = parseFloat(e.target.value);
      if (Number.isFinite(v) && v >= 10000) { state.scrCap = v; OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true)); }
    });
    document.getElementById("scr-q").addEventListener("input", e => { state.scrQuery = e.target.value; OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true)); });
    document.getElementById("scr-level").addEventListener("change", e => { state.scrLevel = e.target.value; OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true)); });
    const toggleBtn = (id, key, cb) => document.getElementById(id).addEventListener("click", e => {
      state[key] = !state[key];
      e.currentTarget.classList.toggle("active", state[key]);
      e.currentTarget.setAttribute("aria-pressed", String(state[key]));
      cb();
    });
    toggleBtn("scr-afford", "scrAfford", () => OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true)));
    toggleBtn("scr-dedup", "scrDedup", () => OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true)));
    document.getElementById("scr-expand").addEventListener("click", e => {
      const open = document.getElementById("scr-tbl-wrap").classList.toggle("expanded");
      e.currentTarget.classList.toggle("active", open);
      e.currentTarget.textContent = open ? "Ringkas tabel" : "Buka semua baris";
    });
    document.getElementById("scr-csv").addEventListener("click", exportCsv);
    document.querySelectorAll("#scr-thead-row th.sortable").forEach(th => th.addEventListener("click", () => {
      const k = th.dataset.sort;
      if (state.scrSort === k) state.scrSortDir = state.scrSortDir === "desc" ? "asc" : "desc";
      else { state.scrSort = k; state.scrSortDir = k === "symbol" ? "asc" : "desc"; }
      OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
    }));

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
    document.querySelectorAll("[data-cap]").forEach(b => b.addEventListener("click", () => { state.cap = Number(b.dataset.cap); syncInputs(); renderChartView(); }));
    [["inp-cap", "cap"], ["inp-entry", "entry"], ["inp-sl", "sl"], ["inp-tp1", "tp1"], ["inp-tp2", "tp2"], ["inp-bfee", "buyFee"], ["inp-sfee", "sellFee"]].forEach(([id, k]) => {
      document.getElementById(id).addEventListener("input", e => {
        const v = parseFloat(e.target.value);
        if (Number.isFinite(v) && v >= 0) { state[k] = v; renderChartView(); }
      });
    });
    document.getElementById("reset-atr").addEventListener("click", () => selectSymbol(state.strat, state.symbol, false));
    document.getElementById("copy-plan").addEventListener("click", e => {
      const m = U.calcPlan(state.entry, state.sl, state.tp1, state.tp2, state.cap, state.buyFee, state.sellFee);
      U.copyText(`${state.symbol} (${U.STRAT_META[state.strat].name})\nModal ${U.rp(state.cap)} -> ${m.lots} lot\nBeli: ${U.pxFmt(m.entry)} | Impas: ${U.pxFmt(m.bep)}\nBatas Rugi: ${U.pxFmt(m.sl)} (${U.rpSigned(m.slPnl)})\nTarget 1: ${U.pxFmt(m.tp1)} (${U.rpSigned(m.tp1Pnl)}) | Target 2: ${U.pxFmt(m.tp2)} (${U.rpSigned(m.tp2Pnl)})`, e.currentTarget);
    });
    document.getElementById("rail-q").addEventListener("input", e => { state.railQuery = e.target.value; renderChartView(); });

    document.getElementById("multi-strat").addEventListener("change", () => { document.getElementById("multi-basket").innerHTML = ""; AN.renderHistoryTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)); });
    document.getElementById("multi-basket").addEventListener("change", () => AN.renderHistoryTab(DATA, state, (s, sym) => selectSymbol(s, sym, true)));

    window.addEventListener("resize", () => {
      if (state.tab === "profit") OV.renderProfitTab(DATA, POOL, state, choosePlan, openStocksForStrat);
      if (state.tab === "chart") window.HKChart.resize();
      if (state.tab === "history") AN.renderHistoryTab(DATA, state, (s, sym) => selectSymbol(s, sym, true));
    });
  }

  function boot() {
    POOL = U.buildMergedPool(DATA);
    const liveDate = ((DATA.meta || {}).bsjp_idx_09 || {}).live_date || DATA.bars_daily_max || "-";
    document.getElementById("update-label").textContent = `Data ${U.fmtDateShort(liveDate)} 2026 | ${POOL.uniqueCount} saham`;
    bindEvents();
    selectSymbol("bsjp_idx_c2c", "", false);
    OV.renderProfitTab(DATA, POOL, state, choosePlan, openStocksForStrat);
    OV.renderStocksTab(DATA, POOL, state, (s, sym) => selectSymbol(s, sym, true));
  }

  Promise.all([
    fetch("./data.json").then(r => r.json()),
    fetch("./candles.json").then(r => r.json()).catch(() => ({ symbols: {} })),
  ]).then(([d, c]) => {
    DATA = d; CANDLES = (c && c.symbols) || {}; boot();
  }).catch(err => {
    document.getElementById("update-label").textContent = "Gagal memuat data: " + err;
  });
})();
