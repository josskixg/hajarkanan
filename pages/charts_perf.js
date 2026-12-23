(function () {
  "use strict";

  const U = window.HKUtils;

  function theme() {
    const light = document.documentElement.getAttribute("data-theme") === "light";
    return light
      ? { grid: "#dce4ee", axis: "#4c6078", ink: "#0f1d2e", base: "#8fa1b5", gain: "#047857", loss: "#be123c", blue: "#1d4ed8", amber: "#92400e", teal: "#0f766e" }
      : { grid: "#213046", axis: "#94a8c0", ink: "#eaf0f7", base: "#5f7692", gain: "#34d399", loss: "#fb7185", blue: "#60a5fa", amber: "#fbbf24", teal: "#2dd4bf" };
  }

  function setupCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(220, Math.floor(rect.width || 400));
    const h = Math.max(100, Math.floor(rect.height || 220));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function showTip(tipEl, boxW, x, y, html) {
    if (!tipEl) return;
    tipEl.innerHTML = html;
    tipEl.classList.remove("hidden");
    const tw = tipEl.offsetWidth || 150;
    const left = Math.min(Math.max(6, x + 12), Math.max(6, boxW - tw - 8));
    tipEl.style.left = left + "px";
    tipEl.style.top = Math.max(4, y - 10) + "px";
  }

  function drawEquityChart(canvas, tipEl, seriesList, opts) {
    if (!canvas || !seriesList.length) return;
    const { compact = false, showDailyBars = false, baseline = 3000000 } = opts || {};
    const c = theme();
    const render = hoverIdx => {
      const { ctx, w, h } = setupCanvas(canvas);
      const dates = seriesList[0].points.map(p => p.date);
      if (!dates.length) return;

      const padL = compact ? 8 : 56;
      const padR = 12;
      const padT = compact ? 10 : 22;
      const padB = compact ? 16 : 24;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;

      let minV = baseline, maxV = baseline;
      let maxAbsPnl = 1;
      for (const s of seriesList) {
        for (const p of s.points) {
          if (p.eq < minV) minV = p.eq;
          if (p.eq > maxV) maxV = p.eq;
          if (Math.abs(p.pnl || 0) > maxAbsPnl) maxAbsPnl = Math.abs(p.pnl || 0);
        }
      }
      const span = Math.max(10000, maxV - minV);
      minV -= span * (showDailyBars ? 0.24 : 0.12);
      maxV += span * 0.12;
      const xAt = i => padL + (dates.length === 1 ? plotW / 2 : (i / (dates.length - 1)) * plotW);
      const yAt = v => padT + ((maxV - v) / (maxV - minV)) * plotH;

      // Grid + Y labels
      ctx.font = "10px JetBrains Mono, monospace";
      const rows = compact ? 2 : 4;
      for (let i = 0; i <= rows; i++) {
        const val = minV + ((maxV - minV) * i) / rows;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        if (!compact) {
          ctx.fillStyle = c.axis;
          ctx.textAlign = "right";
          ctx.fillText((val / 1e6).toFixed(2).replace(".", ",") + "jt", padL - 6, y + 3);
        }
      }
      ctx.textAlign = "left";

      // Baseline Rp 3jt
      const yBase = Math.round(yAt(baseline)) + 0.5;
      ctx.save();
      ctx.strokeStyle = c.base;
      ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(padL, yBase); ctx.lineTo(padL + plotW, yBase); ctx.stroke();
      ctx.restore();

      // Optional daily P&L bars for single hero series
      if (showDailyBars && seriesList.length === 1) {
        const barW = Math.max(3, Math.min(12, (plotW / Math.max(1, dates.length)) * 0.55));
        const barBaseY = padT + plotH;
        const barMaxH = Math.min(28, plotH * 0.28);
        seriesList[0].points.forEach((p, i) => {
          const bh = Math.max(1.5, (Math.abs(p.pnl || 0) / maxAbsPnl) * barMaxH);
          ctx.fillStyle = (p.pnl || 0) >= 0 ? "rgba(16,185,129,0.40)" : "rgba(244,63,94,0.42)";
          ctx.fillRect(xAt(i) - barW / 2, barBaseY - bh, barW, bh);
        });
      }

      // Draw each equity line
      for (const s of seriesList) {
        const col = s.color;
        if (seriesList.length === 1) {
          const grad = ctx.createLinearGradient(0, padT, 0, padT + plotH);
          grad.addColorStop(0, col === c.loss ? "rgba(244,63,94,0.26)" : "rgba(16,185,129,0.26)");
          grad.addColorStop(1, "rgba(16,185,129,0.00)");
          ctx.beginPath();
          s.points.forEach((p, i) => i === 0 ? ctx.moveTo(xAt(i), yAt(p.eq)) : ctx.lineTo(xAt(i), yAt(p.eq)));
          ctx.lineTo(xAt(s.points.length - 1), padT + plotH);
          ctx.lineTo(xAt(0), padT + plotH);
          ctx.closePath();
          ctx.fillStyle = grad;
          ctx.fill();
        }
        ctx.beginPath();
        ctx.strokeStyle = col;
        ctx.lineWidth = s.width || 2;
        s.points.forEach((p, i) => i === 0 ? ctx.moveTo(xAt(i), yAt(p.eq)) : ctx.lineTo(xAt(i), yAt(p.eq)));
        ctx.stroke();

        const last = s.points[s.points.length - 1];
        ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(xAt(s.points.length - 1), yAt(last.eq), 3, 0, Math.PI * 2); ctx.fill();
      }

      // X labels
      ctx.fillStyle = c.axis;
      ctx.font = "10px JetBrains Mono, monospace";
      const ticks = compact ? 3 : 5;
      for (let i = 0; i < ticks; i++) {
        const idx = Math.round((i * (dates.length - 1)) / Math.max(1, ticks - 1));
        ctx.textAlign = i === 0 ? "left" : i === ticks - 1 ? "right" : "center";
        ctx.fillText(dates[idx].slice(5), xAt(idx), h - 4);
      }
      ctx.textAlign = "left";

      // Legend for multi-line
      if (!compact && seriesList.length > 1) {
        let lx = padL;
        ctx.font = "600 10.5px Plus Jakarta Sans, sans-serif";
        for (const s of seriesList) {
          ctx.fillStyle = s.color;
          ctx.fillRect(lx, 6, 10, 3);
          ctx.fillStyle = c.ink;
          ctx.fillText(s.label, lx + 14, 11);
          lx += ctx.measureText(s.label).width + 28;
        }
      }

      if (hoverIdx !== null && hoverIdx >= 0 && hoverIdx < dates.length) {
        const hx = Math.round(xAt(hoverIdx)) + 0.5;
        ctx.save();
        ctx.strokeStyle = c.axis;
        ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(hx, padT); ctx.lineTo(hx, padT + plotH); ctx.stroke();
        ctx.restore();
        const rowsHtml = seriesList.map(s => {
          const pt = s.points[hoverIdx];
          const cls = (pt.eq - baseline) >= 0 ? "gain" : "loss";
          const pnlTxt = pt.pnl != null ? ` (${U.rpSigned(pt.pnl)})` : "";
          return `<div><span style="color:${s.color}">&#9632;</span> ${s.label}: <span class="mono ${cls}">${U.rp(pt.eq)}</span><span class="mute mono">${pnlTxt}</span></div>`;
        }).join("");
        showTip(tipEl, w, hx, padT + 14, `<div class="mono" style="font-weight:700;margin-bottom:2px">${dates[hoverIdx]}</div>${rowsHtml}`);
      } else if (tipEl) {
        tipEl.classList.add("hidden");
      }
    };

    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const padL = compact ? 8 : 56;
      const plotW = Math.max(40, rect.width - padL - 12);
      const rel = e.clientX - rect.left - padL;
      if (rel < 0 || rel > plotW) { render(null); return; }
      const n = seriesList[0].points.length;
      const idx = Math.max(0, Math.min(n - 1, Math.round((rel / plotW) * (n - 1))));
      render(idx);
    };
    canvas.onpointerleave = () => render(null);
  }

  function drawModeComparison(canvas, tipEl, modes) {
    if (!canvas || !modes.length) return;
    const c = theme();
    const render = hoverIdx => {
      const { ctx, w, h } = setupCanvas(canvas);
      const padL = 46, padR = 14, padT = 24, padB = 34;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;

      let minV = 0, maxV = 2;
      for (const m of modes) {
        minV = Math.min(minV, m.ret04, m.ret06, m.dd);
        maxV = Math.max(maxV, m.ret04, m.ret06);
      }
      const pad = Math.max(2, (maxV - minV) * 0.14);
      minV = Math.floor(minV - pad * 0.5);
      maxV = Math.ceil(maxV + pad * 0.5);
      const yAt = v => padT + ((maxV - v) / Math.max(1, maxV - minV)) * plotH;
      const yZero = Math.round(yAt(0)) + 0.5;

      ctx.font = "10px JetBrains Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis;
        ctx.textAlign = "right";
        ctx.fillText(val.toFixed(0) + "%", padL - 6, y + 3);
      }
      ctx.strokeStyle = c.base;
      ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(padL + plotW, yZero); ctx.stroke();

      // Legend
      ctx.textAlign = "left";
      ctx.font = "600 10.5px Plus Jakarta Sans, sans-serif";
      ctx.fillStyle = c.gain; ctx.fillRect(padL, 6, 10, 8);
      ctx.fillStyle = c.ink; ctx.fillText("Ret 0,40%", padL + 14, 14);
      ctx.fillStyle = c.blue; ctx.fillRect(padL + 84, 6, 10, 8);
      ctx.fillStyle = c.ink; ctx.fillText("Ret 0,60% (stress)", padL + 98, 14);
      ctx.fillStyle = c.loss; ctx.beginPath(); ctx.arc(padL + 218, 10, 3.5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = c.ink; ctx.fillText("Max DD", padL + 226, 14);

      const grpW = plotW / modes.length;
      const bw = Math.max(6, Math.min(20, grpW * 0.30));
      modes.forEach((m, i) => {
        const cx = padL + i * grpW + grpW / 2;
        if (hoverIdx === i) {
          ctx.fillStyle = "rgba(59,130,246,0.08)";
          ctx.fillRect(padL + i * grpW, padT, grpW, plotH);
        }
        const y4 = yAt(m.ret04);
        ctx.fillStyle = m.ret04 >= 0 ? c.gain : c.loss;
        ctx.fillRect(cx - bw - 1, Math.min(y4, yZero), bw, Math.max(1.5, Math.abs(y4 - yZero)));
        const y6 = yAt(m.ret06);
        ctx.fillStyle = m.ret06 >= 0 ? c.blue : "#fb7185";
        ctx.fillRect(cx + 1, Math.min(y6, yZero), bw, Math.max(1.5, Math.abs(y6 - yZero)));
        // Max DD marker
        ctx.fillStyle = c.loss;
        ctx.beginPath(); ctx.arc(cx, yAt(m.dd), 3.2, 0, Math.PI * 2); ctx.fill();

        ctx.fillStyle = c.axis;
        ctx.font = "10px JetBrains Mono, monospace";
        ctx.textAlign = "center";
        ctx.fillText(m.key, cx, h - 14);
      });
      ctx.textAlign = "left";

      if (hoverIdx !== null && modes[hoverIdx]) {
        const m = modes[hoverIdx];
        const cx = padL + hoverIdx * grpW + grpW / 2;
        showTip(
          tipEl, w, cx, padT + 20,
          `<div class="mono" style="font-weight:700">${m.key} (${m.avg} emiten/hr)</div>` +
          `<div>0,40%: <span class="mono ${m.ret04 >= 0 ? "gain" : "loss"}">${U.rpSigned(m.pnl04)} (${m.ret04 >= 0 ? "+" : ""}${m.ret04.toFixed(2)}%)</span></div>` +
          `<div>0,60%: <span class="mono ${m.ret06 >= 0 ? "gain" : "loss"}">${m.ret06 >= 0 ? "+" : ""}${m.ret06.toFixed(2)}%</span> | WR ${m.wr ?? "-"}%</div>` +
          `<div>Max DD: <span class="mono loss">${m.dd.toFixed(2)}%</span></div>`
        );
      } else if (tipEl) {
        tipEl.classList.add("hidden");
      }
    };

    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 46;
      const plotW = Math.max(40, rect.width - 60);
      if (rel < 0 || rel > plotW) { render(null); return; }
      render(Math.max(0, Math.min(modes.length - 1, Math.floor((rel / plotW) * modes.length))));
    };
    canvas.onpointerleave = () => render(null);
  }

  function drawMonthlyBars(canvas, tipEl, strategies, ruleKey) {
    if (!canvas) return;
    const c = theme();
    const months = ["2026-10", "2026-11", "2026-12"];
    const mLabels = { "2026-10": "Okt 2026", "2026-11": "Nov 2026", "2026-12": "Des 2026" };
    const cols = { bsjp_idx_09: c.blue, bsjp_idx_c2c: c.gain, bpjs_clean_16: c.amber };

    const items = months.map(m => ({
      month: m,
      label: mLabels[m],
      vals: U.STRAT_ORDER.map(s => {
        const obj = (((strategies[s] || {}).monthly_2026 || {})[m] || {})[ruleKey] || {};
        return { strat: s, name: U.STRAT_META[s].name, cum: obj.cum_04 == null ? 0 : obj.cum_04 * 100, wr: obj.wr_04, tr: obj.trades, color: cols[s] };
      }),
    }));

    const render = hoverIdx => {
      const { ctx, w, h } = setupCanvas(canvas);
      const padL = 46, padR = 14, padT = 26, padB = 30;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;
      let minV = -5, maxV = 5;
      for (const it of items) for (const v of it.vals) { minV = Math.min(minV, v.cum); maxV = Math.max(maxV, v.cum); }
      const pad = Math.max(6, (maxV - minV) * 0.22);
      minV = Math.floor(minV - pad);
      maxV = Math.ceil(maxV + pad);
      const yAt = v => padT + ((maxV - v) / Math.max(1, maxV - minV)) * plotH;
      const yZero = Math.round(yAt(0)) + 0.5;

      ctx.font = "10px JetBrains Mono, monospace";
      for (let i = 0; i <= 4; i++) {
        const val = minV + ((maxV - minV) * i) / 4;
        const y = Math.round(yAt(val)) + 0.5;
        ctx.strokeStyle = c.grid;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
        ctx.fillStyle = c.axis; ctx.textAlign = "right";
        ctx.fillText(val.toFixed(0) + "%", padL - 6, y + 3);
      }
      ctx.strokeStyle = c.base;
      ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(padL + plotW, yZero); ctx.stroke();

      let lx = padL;
      ctx.textAlign = "left";
      ctx.font = "600 10.5px Plus Jakarta Sans, sans-serif";
      for (const s of U.STRAT_ORDER) {
        ctx.fillStyle = cols[s]; ctx.fillRect(lx, 6, 10, 8);
        ctx.fillStyle = c.ink; ctx.fillText(U.STRAT_META[s].name, lx + 14, 14);
        lx += 82;
      }

      const grpW = plotW / items.length;
      const bw = Math.max(10, Math.min(28, grpW * 0.22));
      items.forEach((it, gi) => {
        const gx = padL + gi * grpW + grpW / 2;
        if (hoverIdx === gi) {
          ctx.fillStyle = "rgba(59,130,246,0.07)";
          ctx.fillRect(padL + gi * grpW + 6, padT, grpW - 12, plotH);
        }
        it.vals.forEach((v, si) => {
          const x = gx + (si - 1) * (bw + 5) - bw / 2;
          const y = yAt(v.cum);
          ctx.fillStyle = v.color;
          ctx.fillRect(x, Math.min(y, yZero), bw, Math.max(2, Math.abs(y - yZero)));
          ctx.fillStyle = v.cum >= 0 ? c.ink : c.loss;
          ctx.font = "600 9.5px JetBrains Mono, monospace";
          ctx.textAlign = "center";
          const lblY = v.cum >= 0 ? Math.max(padT + 9, y - 4) : Math.min(padT + plotH - 3, y + 11);
          ctx.fillText((v.cum >= 0 ? "+" : "") + v.cum.toFixed(1) + "%", x + bw / 2, lblY);
        });
        ctx.fillStyle = c.axis;
        ctx.font = "600 11px Plus Jakarta Sans, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(it.label, gx, h - 10);
      });
      ctx.textAlign = "left";

      if (hoverIdx !== null && items[hoverIdx]) {
        const it = items[hoverIdx];
        const html = `<div style="font-weight:700;margin-bottom:2px">${it.label} (${ruleKey})</div>` +
          it.vals.map(v => `<div><span style="color:${v.color}">&#9632;</span> ${v.name}: <span class="mono ${v.cum >= 0 ? "gain" : "loss"}">${v.cum >= 0 ? "+" : ""}${v.cum.toFixed(2)}%</span> <span class="mute">WR ${v.wr == null ? "-" : (v.wr * 100).toFixed(1) + "%"} (${v.tr ?? 0}tr)</span></div>`).join("");
        showTip(tipEl, w, padL + hoverIdx * grpW + grpW / 2, padT + 14, html);
      } else if (tipEl) {
        tipEl.classList.add("hidden");
      }
    };

    render(null);
    canvas.onpointermove = e => {
      const rect = canvas.getBoundingClientRect();
      const rel = e.clientX - rect.left - 46;
      const plotW = Math.max(40, rect.width - 60);
      if (rel < 0 || rel > plotW) { render(null); return; }
      render(Math.max(0, Math.min(items.length - 1, Math.floor((rel / plotW) * items.length))));
    };
    canvas.onpointerleave = () => render(null);
  }

  window.HKPerfCharts = { theme, drawEquityChart, drawModeComparison, drawMonthlyBars };
})();
