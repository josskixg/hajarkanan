(function () {
  "use strict";

  const STRAT_META = {
    bsjp_idx_c2c: {
      id: "bsjp_idx_c2c",
      name: "Beli Sore, Jual Sore",
      short: "Sore -> Sore",
      when: "Beli 16.00, jual besok 16.00",
      rulePlain: "Pilih 1 saham terbaik tiap hari",
      planKey: "bsjp_idx_c2c_top1",
      minEdge: 0.00,
    },
    bpjs_clean_16: {
      id: "bpjs_clean_16",
      name: "Beli Pagi, Jual Sore",
      short: "Pagi -> Sore",
      when: "Beli 10.00, jual hari itu 16.00",
      rulePlain: "Bagi modal hingga 3 saham",
      planKey: "bpjs_clean_16_top3_all",
      minEdge: 0.25,
    },
    bsjp_idx_09: {
      id: "bsjp_idx_09",
      name: "Beli Sore, Jual Pagi",
      short: "Sore -> Pagi",
      when: "Beli 16.00, jual besok 09.00",
      rulePlain: "Bagi modal hingga 3 saham",
      planKey: "bsjp_idx_09_top3_all",
      minEdge: 0.20,
    },
  };
  const STRAT_ORDER = ["bsjp_idx_c2c", "bpjs_clean_16", "bsjp_idx_09"];

  const rp = n => {
    const v = Math.round(Number(n) || 0);
    return (v < 0 ? "-Rp " : "Rp ") + Math.abs(v).toLocaleString("id-ID");
  };
  const rpSigned = n => {
    const v = Math.round(Number(n) || 0);
    if (v === 0) return "Rp 0";
    return (v > 0 ? "+Rp " : "-Rp ") + Math.abs(v).toLocaleString("id-ID");
  };
  const rpShort = n => {
    const v = Number(n) || 0;
    const abs = Math.abs(v);
    const sign = v > 0 ? "+" : v < 0 ? "-" : "";
    if (abs >= 1e6) return sign + "Rp " + (abs / 1e6).toFixed(2).replace(".", ",") + " jt";
    if (abs >= 1e3) return sign + "Rp " + Math.round(abs / 1e3).toLocaleString("id-ID") + " rb";
    return sign + "Rp " + Math.round(abs).toLocaleString("id-ID");
  };
  const pxFmt = n => Number.isFinite(Number(n)) ? Math.round(Number(n)).toLocaleString("id-ID") : "-";
  const pct = (v, mult = 100) => {
    if (v == null || !Number.isFinite(Number(v))) return "-";
    const x = Number(v) * mult;
    return (x >= 0 ? "+" : "") + x.toFixed(2).replace(".", ",") + "%";
  };
  const pct1 = v => v == null || !Number.isFinite(Number(v)) ? "-" : Number(v).toFixed(1).replace(".", ",") + "%";
  const fmtDateShort = iso => {
    if (!iso || typeof iso !== "string") return "-";
    const parts = iso.split("-");
    if (parts.length !== 3) return iso;
    const months = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
    return `${Number(parts[2])} ${months[Number(parts[1])] || parts[1]}`;
  };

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

  function calcPlan(entryIn, slIn, tp1In, tp2In, capIn, buyFeePct, sellFeePct) {
    const bf = Math.max(0, Number(buyFeePct) || 0) / 100;
    const sf = Math.max(0, Number(sellFeePct) || 0) / 100;
    const entry = Math.max(1, Number(entryIn) || 1);
    const sl = Math.max(1, Number(slIn) || roundTick(entry * 0.97, "down"));
    const tp1 = Math.max(1, Number(tp1In) || roundTick(entry * 1.045, "up"));
    const tp2 = Math.max(1, Number(tp2In) || roundTick(entry * 1.075, "up"));
    const cap = Math.max(0, Number(capIn) || 0);
    const bep = roundTick((entry * (1 + bf)) / Math.max(1e-6, 1 - sf), "up");
    const [arb, ara] = araArb(entry);
    const lotCost = entry * 100 * (1 + bf);
    const lots = lotCost > 0 ? Math.floor(cap / lotCost) : 0;
    const shares = lots * 100;
    const cost = shares * entry * (1 + bf);
    const leftover = cap - cost;
    const pnl = px => shares * px * (1 - sf) - cost;
    const netRet = px => ((px * (1 - sf)) / (entry * (1 + bf))) - 1;
    const slNet = netRet(sl), tp1Net = netRet(tp1), tp2Net = netRet(tp2);
    const denom = Math.abs(Math.min(-1e-6, slNet));
    return {
      entry, sl, tp1, tp2, bep, arb, ara, tick: tickSize(entry),
      lots, shares, cost, leftover,
      slPnl: pnl(sl), tp1Pnl: pnl(tp1), tp2Pnl: pnl(tp2),
      slNet, tp1Net, tp2Net,
      rr1: tp1Net > 0 ? (tp1Net / denom) : 0,
      rr2: tp2Net > 0 ? (tp2Net / denom) : 0,
    };
  }

  function classifyLevel(strat, row) {
    const meta = STRAT_META[strat] || { minEdge: 0.2 };
    if (row.is_fca_causal) return { key: "fca", label: "Diblokir (FCA)", cls: "loss", rank: 0 };
    if (row.edge >= meta.minEdge && (strat !== "bsjp_idx_c2c" || row.edge >= 0.08)) {
      return { key: "siap", label: "Prioritas", cls: "gain", rank: 4 };
    }
    if (row.edge >= 0.10) return { key: "bagus", label: "Bagus", cls: "gain", rank: 3 };
    if (row.edge >= 0.05) return { key: "cukup", label: "Cukup", cls: "warn", rank: 2 };
    return { key: "pantau", label: "Pantau", cls: "mute", rank: 1 };
  }

  function buildMergedPool(data) {
    const atrMap = data.atr_map || {};
    const metaMap = data.meta || {};
    const byStrat = {};
    const all = [];

    for (const strat of STRAT_ORDER) {
      const bySym = new Map();
      const liveDate = (metaMap[strat] || {}).live_date || "-";

      for (const r of (data.picks || {})[strat] || []) {
        const sym = String(r.symbol || "").toUpperCase();
        if (!sym) continue;
        bySym.set(sym, { ...r, symbol: sym, strategy: strat, date: r.date || liveDate, source: "picks", ref_value_idr: Number(r.ref_value_idr) || 0 });
      }

      const liveGrid = ((data.sim_3m_multi || {}).live_2026_12_21 || {})[strat] || {};
      for (const bk of Object.keys(liveGrid)) {
        for (const o of (liveGrid[bk] || {}).orders || []) {
          const sym = String(o.symbol || "").toUpperCase();
          if (!sym || bySym.has(sym)) continue;
          const px = Number(o.entry_at || o.price) || 0;
          bySym.set(sym, {
            symbol: sym, strategy: strat, date: liveDate, source: bk,
            ref_price: Number(o.price) || px, ref_value_idr: 0,
            p_up: Number(o.p_up) || 0, p_dn: Number(o.p_dn) || 0, edge: Number(o.edge) || 0,
            is_fca_causal: false,
            trade_plan: {
              entry_at: px,
              stop_loss: o.stop_loss ?? roundTick(px * 0.97, "down"),
              tp1: o.tp1 ?? roundTick(px * 1.045, "up"),
              tp2: o.tp2 ?? roundTick(px * 1.075, "up"),
              atr_14: (atrMap[sym] || {}).atr_14 ?? null,
            },
          });
        }
      }

      const rows = Array.from(bySym.values())
        .sort((a, b) => (b.edge || 0) - (a.edge || 0))
        .map(r => ({ ...r, level: classifyLevel(strat, r) }));
      byStrat[strat] = rows;
      for (const r of rows) all.push(r);
    }

    return { byStrat, all, uniqueCount: new Set(all.map(r => r.symbol)).size };
  }

  function resolvePlanSeries(data, key) {
    const plans = (data.sim_3m || {}).plans || {};
    if (key === "split_t2") {
      const a = (plans["split_bsjp09_1.5m"] || {}).rolling_04;
      const b = (plans["split_bpjs16_1.5m"] || {}).rolling_04;
      if (!a || !b) return null;
      const map = new Map();
      for (const d of a.daily_log || []) map.set(d.date, { date: d.date, pnl_idr: d.pnl_idr, end_equity_idr: d.end_equity_idr, used_idr: d.used_idr, orders: [...d.orders] });
      for (const d of b.daily_log || []) {
        const cur = map.get(d.date) || { date: d.date, pnl_idr: 0, end_equity_idr: 0, used_idr: 0, orders: [] };
        cur.pnl_idr += d.pnl_idr; cur.end_equity_idr += d.end_equity_idr; cur.used_idr += d.used_idr;
        cur.orders.push(...d.orders);
        map.set(d.date, cur);
      }
      const log = Array.from(map.values()).sort((x, y) => x.date.localeCompare(y.date));
      const start = (a.start_capital_idr || 0) + (b.start_capital_idr || 0);
      const end = (a.end_equity_idr || 0) + (b.end_equity_idr || 0);
      return finalizeDailyStats({ label: "Bagi Dua Modal", desc: "Rp 1,5 jt Beli Sore-Pagi + Rp 1,5 jt Beli Pagi-Sore", start, end, log });
    }
    const p = plans[key];
    if (!p || !p.rolling_04) return null;
    const r = p.rolling_04;
    const descMap = {
      bsjp_idx_c2c_top1: ["Beli Sore, Jual Sore", "Beli 16.00, jual besok 16.00 (1 saham terbaik per hari)"],
      bpjs_clean_16_top3_all: ["Beli Pagi, Jual Sore", "Beli 10.00, jual hari itu 16.00 (3 saham per hari)"],
      bsjp_idx_09_top3_all: ["Beli Sore, Jual Pagi", "Beli 16.00, jual besok 09.00 (3 saham per hari)"],
    };
    const [plainLbl, plainDesc] = descMap[key] || [p.title, p.title];
    return finalizeDailyStats({
      label: plainLbl,
      desc: plainDesc,
      start: r.start_capital_idr,
      end: r.end_equity_idr,
      log: r.daily_log || [],
      ret06: (p.rolling_06 || {}).return_pct,
      pnl06: (p.rolling_06 || {}).total_pnl_idr,
    });
  }

  function finalizeDailyStats(base) {
    const log = base.log || [];
    const totalPnl = base.end - base.start;
    const winDays = log.filter(d => (d.pnl_idr || 0) > 0).length;
    const lossDays = log.filter(d => (d.pnl_idr || 0) < 0).length;
    const flatDays = log.length - winDays - lossDays;
    const avgDaily = log.length ? totalPnl / log.length : 0;
    const best = log.reduce((acc, d) => (!acc || d.pnl_idr > acc.pnl_idr ? d : acc), null);
    const worst = log.reduce((acc, d) => (!acc || d.pnl_idr < acc.pnl_idr ? d : acc), null);
    return {
      ...base,
      totalPnl,
      returnPct: base.start > 0 ? (totalPnl / base.start) * 100 : 0,
      days: log.length,
      winDays, lossDays, flatDays,
      avgDaily,
      bestDay: best,
      worstDay: worst,
    };
  }

  function downloadCsv(filename, headers, rows) {
    const esc = v => {
      const s = v == null ? "" : String(v);
      return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    const csv = [headers.map(esc).join(","), ...rows.map(r => r.map(esc).join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function copyText(text, btn) {
    const done = () => {
      if (!btn) return;
      const old = btn.textContent;
      btn.textContent = "Tersalin";
      setTimeout(() => { btn.textContent = old; }, 1400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(() => {});
    } else {
      const ta = document.createElement("textarea");
      ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (_err) { /* ignore */ }
      ta.remove();
    }
  }

  window.HKUtils = {
    STRAT_META, STRAT_ORDER, rp, rpSigned, rpShort, pxFmt, pct, pct1, fmtDateShort,
    tickSize, roundTick, araArb, calcPlan, classifyLevel,
    buildMergedPool, resolvePlanSeries, downloadCsv, copyText,
  };
})();
