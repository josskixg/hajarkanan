(function () {
  "use strict";

  const U = window.HKUtils;
  const C = window.HKPerfCharts;

  function resolveHeroPlan(data, heroKey) {
    if (heroKey === "split_t2") {
      return U.buildCombinedSplitSeries(data);
    }
    const p = ((data.sim_3m || {}).plans || {})[heroKey];
    if (!p || !p.rolling_04) return null;
    return {
      title: p.title,
      start_capital_idr: p.rolling_04.start_capital_idr,
      end_equity_idr: p.rolling_04.end_equity_idr,
      total_pnl_idr: p.rolling_04.total_pnl_idr,
      return_pct: p.rolling_04.return_pct,
      trades_filled: p.rolling_04.trades_filled,
      trades_won: p.rolling_04.trades_won,
      win_rate_pct: p.rolling_04.win_rate_pct,
      daily_log: p.rolling_04.daily_log || [],
      flat_pnl: (p.flat_04 || {}).total_pnl_idr,
      ret06: (p.rolling_06 || {}).return_pct,
    };
  }

  function renderHero(data, pool, state, onSelectHero) {
    const plan = resolveHeroPlan(data, state.heroKey) || resolveHeroPlan(data, "bsjp_idx_c2c_top1");
    if (!plan) return;
    const isGain = plan.total_pnl_idr >= 0;

    document.getElementById("hero-eyebrow").textContent = `${plan.title} | Strict OOS Nov 2026`;
    const pnlEl = document.getElementById("hero-pnl");
    pnlEl.textContent = U.rpSigned(plan.total_pnl_idr);
    pnlEl.className = "hero-pnl " + (isGain ? "gain" : "loss");

    const retEl = document.getElementById("hero-ret");
    retEl.textContent = (plan.return_pct >= 0 ? "+" : "") + plan.return_pct.toFixed(2).replace(".", ",") + "%";
    retEl.className = "hero-ret " + (isGain ? "gain" : "loss");

    const extra = [];
    extra.push(`<span>Equity akhir <strong>${U.rp(plan.end_equity_idr)}</strong></span>`);
    extra.push(`<span>Win rate <strong>${U.pctPlain(plan.win_rate_pct)}</strong> (${plan.trades_won}/${plan.trades_filled})</span>`);
    if (plan.ret06 != null) {
      extra.push(`<span>Fee 0,60% <strong class="${plan.ret06 >= 0 ? "gain" : "loss"}">${plan.ret06 >= 0 ? "+" : ""}${plan.ret06.toFixed(2).replace(".", ",")}%</strong></span>`);
    }
    extra.push(`<span>Pool live <strong>${pool.uniqueCount} emiten</strong> (${pool.all.length} sinyal)</span>`);
    document.getElementById("hero-metrics").innerHTML = extra.join("");

    document.querySelectorAll("#hero-series-pills .pill").forEach(b => {
      b.classList.toggle("active", b.dataset.hero === state.heroKey);
    });

    const pal = C.theme();
    const heroPts = plan.daily_log.map(d => ({ date: d.date, eq: d.end_equity_idr, pnl: d.pnl_idr }));
    C.drawEquityChart(
      document.getElementById("hero-equity-canvas"),
      document.getElementById("hero-chart-tip"),
      [{ label: plan.title, color: isGain ? pal.gain : pal.loss, width: 2.2, points: heroPts }],
      { compact: true, showDailyBars: true, baseline: plan.start_capital_idr }
    );

    const pulseRows = [
      { strat: "bsjp_idx_c2c", hero: "bsjp_idx_c2c_top1", rule: "top1_all_days", tag: "OOF terbaik" },
      { strat: "bpjs_clean_16", hero: "bpjs_clean_16_top3_all", rule: "top3_edge_025", tag: "PF tertinggi" },
      { strat: "bsjp_idx_09", hero: "bsjp_idx_09_top3_all", rule: "top3_edge_020", tag: "Pool terbanyak" },
    ];
    document.getElementById("hero-pulse").innerHTML = pulseRows.map(pr => {
      const m = U.STRAT_META[pr.strat];
      const pl = resolveHeroPlan(data, pr.hero);
      const ev = (((data.strategies || {})[pr.strat] || {}).daily_eval || {})[pr.rule] || {};
      const cnt = (pool.byStrat[pr.strat] || []).length;
      const isPos = (pl ? pl.total_pnl_idr : 0) >= 0;
      return `<button type="button" class="pulse-row ${state.heroKey === pr.hero ? "active" : ""}" data-hero="${pr.hero}" data-strat="${pr.strat}">
        <div>
          <div class="pulse-name">${m.name} <span class="badge no-dot accent" style="font-size:11px;padding:1px 6px">${cnt} emiten</span></div>
          <div class="pulse-sub">${m.window} | OOF 567d ${ev.cum_04 == null ? "-" : U.pct(ev.cum_04)} (PF ${ev.pf_04 ?? "-"})</div>
        </div>
        <div>
          <div class="pulse-val ${isPos ? "gain" : "loss"}">${pl ? U.rpCompact(pl.total_pnl_idr) : "-"}</div>
          <div class="pulse-subval">${pl ? ((pl.return_pct >= 0 ? "+" : "") + pl.return_pct.toFixed(2).replace(".", ",") + "% | WR " + U.pctPlain(pl.win_rate_pct)) : "-"}</div>
        </div>
      </button>`;
    }).join("");

    document.querySelectorAll("#hero-pulse .pulse-row").forEach(btn => {
      btn.addEventListener("click", () => onSelectHero(btn.dataset.hero, btn.dataset.strat));
    });
  }

  function renderScreener(data, pool, state, onOpenChart) {
    const counts = {
      all: pool.all.length,
      bsjp_idx_09: (pool.byStrat.bsjp_idx_09 || []).length,
      bsjp_idx_c2c: (pool.byStrat.bsjp_idx_c2c || []).length,
      bpjs_clean_16: (pool.byStrat.bpjs_clean_16 || []).length,
    };
    document.getElementById("tab-cnt-screener").textContent = String(pool.uniqueCount);
    document.getElementById("scr-sub").textContent = `Menampilkan gabungan ${pool.all.length} sinyal dari ${pool.uniqueCount} emiten unik BEI (snapshot 2026-12-21, naik dari 10/strategi)`;

    const pillHtml = [
      { id: "all", label: "Semua" },
      ...U.STRAT_ORDER.map(s => ({ id: s, label: U.STRAT_META[s].name })),
    ].map(x => `<button type="button" class="pill ${state.scrStrat === x.id ? "active" : ""}" data-sstrat="${x.id}">${x.label} <span class="cnt">${counts[x.id]}</span></button>`).join("");
    document.getElementById("scr-strat-pills").innerHTML = pillHtml;
    document.querySelectorAll("#scr-strat-pills .pill").forEach(b => {
      b.addEventListener("click", () => {
        state.scrStrat = b.dataset.sstrat;
        renderScreener(data, pool, state, onOpenChart);
      });
    });

    const q = state.scrQuery.trim().toUpperCase();
    const minEdge = Number(state.scrEdge);
    const baseList = state.scrStrat === "all" ? pool.all : (pool.byStrat[state.scrStrat] || []);

    let rows = baseList.map(r => {
      const tp = r.trade_plan || {};
      const m = U.calcPlan(
        tp.entry_at || r.ref_price,
        tp.stop_loss,
        tp.tp1,
        tp.tp2,
        state.scrCap,
        state.buyFee,
        state.sellFee
      );
      return { r, m, tp };
    }).filter(({ r, m }) => {
      if (q && !r.symbol.includes(q)) return false;
      if (minEdge > -0.5 && (r.edge || 0) < minEdge) return false;
      if (state.scrTier === "actionable" && r.tier.key !== "actionable") return false;
      if (state.scrTier === "high" && r.tier.rank < 3) return false;
      if (state.scrTier === "pos" && r.tier.rank < 2) return false;
      if (state.scrAfford && m.lots < 1) return false;
      return true;
    });

    if (state.scrDedup) {
      const best = new Map();
      for (const item of rows) {
        const prev = best.get(item.r.symbol);
        if (!prev || (item.r.edge || 0) > (prev.r.edge || 0)) best.set(item.r.symbol, item);
      }
      rows = Array.from(best.values());
    }

    const sortVal = (item, key) => {
      const { r, m } = item;
      switch (key) {
        case "symbol": return r.symbol;
        case "entry": return m.entry;
        case "sl_pct": return m.slNet;
        case "tp1_pct": return m.tp1Net;
        case "tp2_pct": return m.tp2Net;
        case "tp1_pnl": return m.tp1Pnl;
        case "sl_pnl": return m.slPnl;
        case "rr1": return m.rr1;
        case "lots": return m.lots;
        case "p_up": return r.p_up;
        case "p_dn": return r.p_dn;
        default: return r.edge;
      }
    };
    const dir = state.scrSortDir === "asc" ? 1 : -1;
    rows.sort((a, b) => {
      const va = sortVal(a, state.scrSort);
      const vb = sortVal(b, state.scrSort);
      if (typeof va === "string") return va.localeCompare(vb) * dir;
      return ((va || 0) - (vb || 0)) * dir;
    });

    document.querySelectorAll("#scr-thead-row th.sortable").forEach(th => {
      const active = th.dataset.sort === state.scrSort;
      th.classList.toggle("sort-active", active);
      th.classList.toggle("sort-asc", active && state.scrSortDir === "asc");
    });

    const avgTp1 = rows.length ? rows.reduce((s, x) => s + x.m.tp1Net, 0) / rows.length : 0;
    const avgRr = rows.length ? rows.reduce((s, x) => s + x.m.rr1, 0) / rows.length : 0;
    const affordN = rows.filter(x => x.m.lots >= 1).length;
    const maxEdge = rows.length ? Math.max(...rows.map(x => x.r.edge || 0)) : 0;
    const avgTp1Rp = rows.length ? rows.reduce((s, x) => s + x.m.tp1Pnl, 0) / rows.length : 0;

    document.getElementById("scr-summary").innerHTML = `
      <div class="stat-tile"><div class="lbl">Tampil / Unik</div><div class="val">${rows.length} <span class="mute" style="font-size:12px">(${new Set(rows.map(x => x.r.symbol)).size} emiten)</span></div><div class="sub">${affordN} muat >= 1 lot di ${U.rpCompact(state.scrCap)}</div></div>
      <div class="stat-tile"><div class="lbl">Rata2 Potensi TP1</div><div class="val gain">${U.rpCompact(avgTp1Rp)}</div><div class="sub">Net ${U.pct(avgTp1)} per slot (after fee)</div></div>
      <div class="stat-tile"><div class="lbl">Rata2 R:R Net</div><div class="val accent">1 : ${avgRr.toFixed(2).replace(".", ",")}</div><div class="sub">Target TP1 dibanding risiko SL</div></div>
      <div class="stat-tile"><div class="lbl">Edge Tertinggi</div><div class="val ${maxEdge >= 0.15 ? "gain" : "amber"}">${maxEdge >= 0 ? "+" : ""}${maxEdge.toFixed(4)}</div><div class="sub">P_up - 0,8 * P_dn</div></div>
    `;

    const maxEdgeScale = Math.max(0.20, maxEdge);
    document.getElementById("scr-tbody").innerHTML = rows.map(({ r, m, tp }) => {
      const ePct = Math.max(0, Math.min(100, ((r.edge || 0) / maxEdgeScale) * 100));
      const valTxt = r.ref_value_idr > 0 ? `Val ${(r.ref_value_idr / 1e9).toFixed(1)}M` : `Dari ${r.source}`;
      const sel = r.symbol === state.symbol && r.strategy === state.strat;
      const lotTxt = m.lots >= 1 ? `${m.lots} lot` : `<span class="loss">Kurang</span>`;
      return `<tr class="click-row ${sel ? "sel-row" : ""}" data-strat="${r.strategy}" data-sym="${r.symbol}">
        <td class="sticky-sym"><div class="sym-cell"><span class="sym-ticker">${r.symbol}</span><span class="sym-meta">${valTxt} | ATR ${tp.atr_14 ?? "-"}</span></div></td>
        <td><span class="badge ${r.tier.cls}">${r.tier.label}</span></td>
        <td style="font-family:var(--font-body)">${U.STRAT_META[r.strategy].name}</td>
        <td class="num"><b>${U.pxFmt(m.entry)}</b></td>
        <td class="num loss">${U.pxFmt(m.sl)} <span class="mute">(${U.pct(m.slNet)})</span></td>
        <td class="num gain">${U.pxFmt(m.tp1)} <span class="mute">(${U.pct(m.tp1Net)})</span></td>
        <td class="num gain">${U.pxFmt(m.tp2)} <span class="mute">(${U.pct(m.tp2Net)})</span></td>
        <td class="num gain"><b>${m.lots >= 1 ? U.rpSigned(m.tp1Pnl) : "-"}</b></td>
        <td class="num loss">${m.lots >= 1 ? U.rpSigned(m.slPnl) : "-"}</td>
        <td class="num accent"><b>1:${m.rr1.toFixed(2)}</b></td>
        <td class="num">${lotTxt}</td>
        <td class="num">${(r.p_up * 100).toFixed(0)}% <span class="mute">/ ${(r.p_dn * 100).toFixed(0)}%</span></td>
        <td class="num"><div class="edge-bar"><div class="edge-track"><div class="edge-fill ${r.edge < 0.10 ? "warn" : ""}" style="width:${ePct.toFixed(0)}%"></div></div><b class="${r.edge >= 0.10 ? "gain" : ""}">${r.edge >= 0 ? "+" : ""}${r.edge.toFixed(4)}</b></div></td>
      </tr>`;
    }).join("") || `<tr><td colspan="13" class="mute" style="text-align:center;padding:24px">Tidak ada emiten yang cocok dengan filter. Tekan <b>Esc</b> atau turunkan filter Edge.</td></tr>`;

    document.querySelectorAll("#scr-tbody tr.click-row").forEach(tr => {
      tr.addEventListener("click", () => onOpenChart(tr.dataset.strat, tr.dataset.sym));
    });

    window.__HK_LAST_SCR_ROWS__ = rows;
  }

  function renderOverviewCharts(data, ruleKey) {
    const pal = C.theme();
    const plans = (data.sim_3m || {}).plans || {};
    const split = U.buildCombinedSplitSeries(data);
    const specs = [
      { key: "bsjp_idx_c2c_top1", label: "C2C Top-1", color: pal.gain, width: 2.3 },
      { key: "bpjs_clean_16_top3_all", label: "BPJS Top-3", color: pal.amber, width: 2 },
      { key: "bsjp_idx_09_top3_all", label: "BSJP09 Top-3", color: pal.blue, width: 2 },
    ];
    const seriesList = specs.map(sp => {
      const r = (plans[sp.key] || {}).rolling_04;
      if (!r) return null;
      return { label: sp.label, color: sp.color, width: sp.width, points: r.daily_log.map(d => ({ date: d.date, eq: d.end_equity_idr, pnl: d.pnl_idr })) };
    }).filter(Boolean);
    if (split) {
      seriesList.push({ label: "Split T+2", color: pal.teal, width: 1.8, points: split.daily_log.map(d => ({ date: d.date, eq: d.end_equity_idr, pnl: d.pnl_idr })) });
    }
    C.drawEquityChart(
      document.getElementById("ov-equity-canvas"),
      document.getElementById("ov-equity-tip"),
      seriesList,
      { compact: false, showDailyBars: false, baseline: 3000000 }
    );
    C.drawMonthlyBars(
      document.getElementById("ov-monthly-canvas"),
      document.getElementById("ov-monthly-tip"),
      data.strategies || {},
      ruleKey || "top3_all"
    );
  }

  window.HKViewsOverview = { renderHero, renderScreener, renderOverviewCharts, resolveHeroPlan };
})();
