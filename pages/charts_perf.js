(function () {
  "use strict";

  const U = window.HKUtils;

  function theme() {
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    return dark
      ? { grid: "#223349", axis: "#9cb0c7", ink: "#eef2f7", base: "#697e99", gain: "#3dd39c", loss: "#f98279", navy: "#6ba4f5", amber: "#f5b951" }
      : { grid: "#e6ecf2", axis: "#52657c", ink: "#0f1d2e", base: "#94a3b8", gain: "#00875a", loss: "#c22e24", navy: "#0f2a54", amber: "#b46509" };
  }

  function setup(canvas) {
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(220, Math.floor(rect.width || 400));
    const h = Math.max(160, Math.floor(rect.height || 230));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) { canvas.width = w * dpr; canvas.height = h * dpr; }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function placeTip(tipEl, boxW, x, y, html) {
    if (!tipEl) return;
    tipEl.innerHTML = html;
    tipEl.classList.remove("hidden");
    const tw = tipEl.offsetWidth || 160;
    tipEl.style.left = Math.min(Math.max(6, x + 10), Math.max(6, boxW - tw - 8)) + "px";
    tipEl.style.top = Math.max(6, y - 6) + "px";
  }

  function drawDailyPnlBars(canvas, tipEl, log) {
    if (!canvas || !log.length) return;
    const c = theme();
    const render = hover => {
      const { ctx, w, h } = setup(canvas);
      const padL = 56, padR = 10, padT = 16, padB = 26;
      const plotW = w - padL - padR, plotH = h - padT - padB;
      let minV = 0, maxV = 0;
      for (const d of log) { minV = Math.min(minV, d.pnl_idr || 0); maxV = Math.max(maxV, d.pnl_idr || 0); }
      const span = Math.max(50000, maxV - minV);
      minV -= span * 0.12; maxV += span * 0.12;
      const yAt = v => padT + ((maxV - v) / (maxV - minV)) * plotH;
      const yZero = Math.round(yAt(0)) + 0.5;

      ctx.font = "10.5px IBM Plex Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis; ctx.textAlign = "right";
        const lbl = Math.abs(val) >= 1000 ? Math.round(val / 1000) + "rb" : "0";
        ctx.fillText(lbl, padL - 6, y + 3.5);
      }
      ctx.strokeStyle = c.base; ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(padL + plotW, yZero); ctx.stroke();

      const step = plotW / log.length;
      const bw = Math.max(4, Math.min(18, step * 0.68));
      log.forEach((d, i) => {
        const cx = padL + i * step + step / 2;
        if (hover === i) { ctx.fillStyle = "rgba(15,42,84,0.06)"; ctx.fillRect(padL + i * step, padT, step, plotH); }
        const v = d.pnl_idr || 0;
        const y = yAt(v);
        ctx.fillStyle = v >= 0 ? c.gain : c.loss;
        ctx.fillRect(cx - bw / 2, Math.min(y, yZero), bw, Math.max(2, Math.abs(y - yZero)));
        if (i === 0 || i === Math.floor(log.length / 2) || i === log.length - 1) {
          ctx.fillStyle = c.axis; ctx.textAlign = i === 0 ? "left" : i === log.length - 1 ? "right" : "center";
          ctx.fillText(U.fmtDateShort(d.date), cx, h - 8);
        }
      });
      ctx.textAlign = "left";

      if (hover !== null && log[hover]) {
        const d = log[hover];
        const syms = (d.orders || []).filter(o => o.lots > 0).map(o => o.symbol).join(", ") || "tidak ada order";
        const cls = d.pnl_idr >= 0 ? "gain" : "loss";
        placeTip(tipEl, w, padL + hover * step + step / 2, padT + 14,
          `<b>${U.fmtDateShort(d.date)}</b><br/><span class="mono ${cls}"><b>${U.rpSigned(d.pnl_idr)}</b></span><br/><span class="mute">Saham: ${syms}</span>`);
      } else if (tipEl) tipEl.classList.add("hidden");
    };
    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 56, pw = Math.max(40, rect.width - 66);
      if (rel < 0 || rel > pw) { render(null); return; }
      render(Math.max(0, Math.min(log.length - 1, Math.floor((rel / pw) * log.length))));
    };
    canvas.onpointerleave = () => render(null);
  }

  function drawSaldoLine(canvas, tipEl, log, baseline) {
    if (!canvas || !log.length) return;
    const c = theme();
    const render = hover => {
      const { ctx, w, h } = setup(canvas);
      const padL = 56, padR = 12, padT = 16, padB = 26;
      const plotW = w - padL - padR, plotH = h - padT - padB;
      let minV = baseline, maxV = baseline;
      for (const d of log) { minV = Math.min(minV, d.end_equity_idr); maxV = Math.max(maxV, d.end_equity_idr); }
      const span = Math.max(40000, maxV - minV);
      minV -= span * 0.14; maxV += span * 0.14;
      const xAt = i => padL + (log.length === 1 ? plotW / 2 : (i / (log.length - 1)) * plotW);
      const yAt = v => padT + ((maxV - v) / (maxV - minV)) * plotH;

      ctx.font = "10.5px IBM Plex Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis; ctx.textAlign = "right";
        ctx.fillText((val / 1e6).toFixed(2).replace(".", ",") + "jt", padL - 6, y + 3.5);
      }

      const yb = Math.round(yAt(baseline)) + 0.5;
      ctx.save(); ctx.strokeStyle = c.base; ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(padL, yb); ctx.lineTo(padL + plotW, yb); ctx.stroke(); ctx.restore();

      const lastUp = log[log.length - 1].end_equity_idr >= baseline;
      ctx.beginPath();
      ctx.strokeStyle = lastUp ? c.gain : c.loss;
      ctx.lineWidth = 2.2;
      log.forEach((d, i) => i === 0 ? ctx.moveTo(xAt(i), yAt(d.end_equity_idr)) : ctx.lineTo(xAt(i), yAt(d.end_equity_idr)));
      ctx.stroke();

      ctx.fillStyle = c.axis;
      for (const idx of [0, Math.floor((log.length - 1) / 2), log.length - 1]) {
        ctx.textAlign = idx === 0 ? "left" : idx === log.length - 1 ? "right" : "center";
        ctx.fillText(U.fmtDateShort(log[idx].date), xAt(idx), h - 8);
      }
      ctx.textAlign = "left";

      if (hover !== null && log[hover]) {
        const d = log[hover], hx = xAt(hover), hy = yAt(d.end_equity_idr);
        ctx.fillStyle = lastUp ? c.gain : c.loss;
        ctx.beginPath(); ctx.arc(hx, hy, 4, 0, Math.PI * 2); ctx.fill();
        const diff = d.end_equity_idr - baseline;
        placeTip(tipEl, w, hx, Math.min(hy, padT + 40),
          `<b>${U.fmtDateShort(d.date)}</b><br/>Saldo: <span class="mono"><b>${U.rp(d.end_equity_idr)}</b></span><br/>Selisih modal: <span class="mono ${diff >= 0 ? "gain" : "loss"}">${U.rpSigned(diff)}</span>`);
      } else if (tipEl) tipEl.classList.add("hidden");
    };
    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 56, pw = Math.max(40, rect.width - 68);
      if (rel < 0 || rel > pw) { render(null); return; }
      render(Math.max(0, Math.min(log.length - 1, Math.round((rel / pw) * (log.length - 1)))));
    };
    canvas.onpointerleave = () => render(null);
  }

  function drawModeBars(canvas, tipEl, modes) {
    if (!canvas || !modes.length) return;
    const c = theme();
    const render = hover => {
      const { ctx, w, h } = setup(canvas);
      const padL = 46, padR = 12, padT = 18, padB = 34;
      const plotW = w - padL - padR, plotH = h - padT - padB;
      let minV = 0, maxV = 2;
      for (const m of modes) { minV = Math.min(minV, m.ret04); maxV = Math.max(maxV, m.ret04); }
      const pad = Math.max(2, (maxV - minV) * 0.2);
      minV = Math.floor(minV - pad * 0.4); maxV = Math.ceil(maxV + pad);
      const yAt = v => padT + ((maxV - v) / Math.max(1, maxV - minV)) * plotH;
      const yZero = Math.round(yAt(0)) + 0.5;

      ctx.font = "10.5px IBM Plex Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis; ctx.textAlign = "right"; ctx.fillText(val.toFixed(0) + "%", padL - 6, y + 3.5);
      }
      ctx.strokeStyle = c.base; ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(padL + plotW, yZero); ctx.stroke();

      const grpW = plotW / modes.length, bw = Math.max(10, Math.min(34, grpW * 0.56));
      modes.forEach((m, i) => {
        const cx = padL + i * grpW + grpW / 2;
        const y = yAt(m.ret04);
        ctx.fillStyle = m.ret04 >= 0 ? c.gain : c.loss;
        ctx.fillRect(cx - bw / 2, Math.min(y, yZero), bw, Math.max(2, Math.abs(y - yZero)));
        ctx.fillStyle = c.ink; ctx.font = "600 10px IBM Plex Mono, monospace"; ctx.textAlign = "center";
        ctx.fillText((m.ret04 >= 0 ? "+" : "") + m.ret04.toFixed(1) + "%", cx, m.ret04 >= 0 ? Math.max(padT + 9, y - 4) : Math.min(padT + plotH - 2, y + 11));
        ctx.fillStyle = c.axis; ctx.font = "10px Plus Jakarta Sans, sans-serif";
        ctx.fillText(m.shortLabel, cx, h - 10);
      });
      ctx.textAlign = "left";

      if (hover !== null && modes[hover]) {
        const m = modes[hover];
        placeTip(tipEl, w, padL + hover * grpW + grpW / 2, padT + 18,
          `<b>${m.label}</b><br/>Hasil: <span class="mono ${m.pnl04 >= 0 ? "gain" : "loss"}"><b>${U.rpSigned(m.pnl04)}</b> (${m.ret04 >= 0 ? "+" : ""}${m.ret04.toFixed(2)}%)</span><br/><span class="mute">Menang ${m.wr ?? "-"}% | Turun terdalam ${m.dd.toFixed(2)}%</span>`);
      } else if (tipEl) tipEl.classList.add("hidden");
    };
    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 46, pw = Math.max(40, rect.width - 58);
      if (rel < 0 || rel > pw) { render(null); return; }
      render(Math.max(0, Math.min(modes.length - 1, Math.floor((rel / pw) * modes.length))));
    };
    canvas.onpointerleave = () => render(null);
  }

  function drawMonthlyBars(canvas, tipEl, strategies) {
    if (!canvas) return;
    const c = theme();
    const months = ["2026-10", "2026-11", "2026-12"];
    const mNames = { "2026-10": "Okt 2026", "2026-11": "Nov 2026", "2026-12": "Des 2026" };
    const cols = { bsjp_idx_c2c: c.gain, bpjs_clean_16: c.amber, bsjp_idx_09: c.navy };
    const items = months.map(m => ({
      m, label: mNames[m],
      vals: U.STRAT_ORDER.map(s => {
        const o = (((strategies[s] || {}).monthly_2026 || {})[m] || {}).top3_all || {};
        return { s, name: U.STRAT_META[s].short, cum: (o.cum_04 || 0) * 100, wr: o.wr_04, color: cols[s] };
      }),
    }));
    const render = hover => {
      const { ctx, w, h } = setup(canvas);
      const padL = 46, padR = 12, padT = 26, padB = 28;
      const plotW = w - padL - padR, plotH = h - padT - padB;
      let minV = -5, maxV = 5;
      for (const it of items) for (const v of it.vals) { minV = Math.min(minV, v.cum); maxV = Math.max(maxV, v.cum); }
      const pad = Math.max(8, (maxV - minV) * 0.22);
      minV = Math.floor(minV - pad); maxV = Math.ceil(maxV + pad);
      const yAt = v => padT + ((maxV - v) / Math.max(1, maxV - minV)) * plotH;
      const yZero = Math.round(yAt(0)) + 0.5;

      ctx.font = "10.5px IBM Plex Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis; ctx.textAlign = "right"; ctx.fillText(val.toFixed(0) + "%", padL - 6, y + 3.5);
      }
      ctx.strokeStyle = c.base; ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(padL + plotW, yZero); ctx.stroke();

      let lx = padL; ctx.textAlign = "left"; ctx.font = "600 11px Plus Jakarta Sans, sans-serif";
      for (const s of U.STRAT_ORDER) {
        ctx.fillStyle = cols[s]; ctx.fillRect(lx, 6, 10, 8);
        ctx.fillStyle = c.ink; ctx.fillText(U.STRAT_META[s].short, lx + 14, 14);
        lx += 96;
      }

      const grpW = plotW / items.length, bw = Math.max(12, Math.min(30, grpW * 0.22));
      items.forEach((it, gi) => {
        const gx = padL + gi * grpW + grpW / 2;
        it.vals.forEach((v, si) => {
          const x = gx + (si - 1) * (bw + 6) - bw / 2, y = yAt(v.cum);
          ctx.fillStyle = v.color; ctx.fillRect(x, Math.min(y, yZero), bw, Math.max(2, Math.abs(y - yZero)));
          ctx.fillStyle = c.ink; ctx.font = "600 10px IBM Plex Mono, monospace"; ctx.textAlign = "center";
          ctx.fillText((v.cum >= 0 ? "+" : "") + v.cum.toFixed(1) + "%", x + bw / 2, v.cum >= 0 ? Math.max(padT + 9, y - 4) : Math.min(padT + plotH - 2, y + 12));
        });
        ctx.fillStyle = c.axis; ctx.font = "600 11px Plus Jakarta Sans, sans-serif"; ctx.textAlign = "center";
        ctx.fillText(it.label, gx, h - 8);
      });
      ctx.textAlign = "left";

      if (hover !== null && items[hover]) {
        const it = items[hover];
        placeTip(tipEl, w, padL + hover * grpW + grpW / 2, padT + 14,
          `<b>${it.label}</b><br/>` + it.vals.map(v => `${v.name}: <span class="mono ${v.cum >= 0 ? "gain" : "loss"}">${v.cum >= 0 ? "+" : ""}${v.cum.toFixed(2)}%</span>`).join("<br/>"));
      } else if (tipEl) tipEl.classList.add("hidden");
    };
    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 46, pw = Math.max(40, rect.width - 58);
      if (rel < 0 || rel > pw) { render(null); return; }
      render(Math.max(0, Math.min(items.length - 1, Math.floor((rel / pw) * items.length))));
    };
    canvas.onpointerleave = () => render(null);
  }

  window.HKPerfCharts = { drawDailyPnlBars, drawSaldoLine, drawModeBars, drawMonthlyBars };
})();
