(function () {
  "use strict";

  let lwChart = null;
  let lwCandle = null;
  let lwVol = null;
  let lwLines = [];
  let lwLastTf = null;
  let canvasState = null;

  function palette() {
    const light = document.documentElement.getAttribute("data-theme") === "light";
    return light
      ? { bg: "#ffffff", grid: "#e2e8f0", text: "#475569", up: "#059669", dn: "#dc2626", entry: "#2563eb", tp1: "#059669", tp2: "#16a34a", sl: "#dc2626", bep: "#d97706", cross: "#64748b", tpFill: "rgba(5,150,105,0.10)", slFill: "rgba(220,38,38,0.10)" }
      : { bg: "#131722", grid: "#1e222d", text: "#9ca3af", up: "#089981", dn: "#f23645", entry: "#2962ff", tp1: "#089981", tp2: "#22c55e", sl: "#f23645", bep: "#f59e0b", cross: "#64748b", tpFill: "rgba(8,153,129,0.11)", slFill: "rgba(242,54,69,0.12)" };
  }

  function fmtPx(v) {
    return Number.isFinite(v) ? Math.round(v).toLocaleString("id-ID") : "-";
  }

  function fmtLabel(t) {
    if (typeof t === "string") return t.slice(5);
    const d = new Date(t * 1000);
    const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(d.getUTCDate()).padStart(2, "0");
    const hh = String(d.getUTCHours()).padStart(2, "0");
    return `${dd}/${mm} ${hh}:00`;
  }

  function buildPriceSpecs(lv, c) {
    if (!lv) return [];
    const specs = [];
    if (Number.isFinite(lv.tp2)) specs.push({ key: "TP2", price: lv.tp2, color: c.tp2, style: 0, width: 1, title: `TP2 ${fmtPx(lv.tp2)}` });
    if (Number.isFinite(lv.tp1)) specs.push({ key: "TP1", price: lv.tp1, color: c.tp1, style: 2, width: 2, title: `TP1 ${fmtPx(lv.tp1)}` });
    if (Number.isFinite(lv.bep)) specs.push({ key: "BEP", price: lv.bep, color: c.bep, style: 3, width: 1, title: `BEP ${fmtPx(lv.bep)}` });
    if (Number.isFinite(lv.entry)) specs.push({ key: "ENTRY", price: lv.entry, color: c.entry, style: 0, width: 2, title: `ENTRY ${fmtPx(lv.entry)}` });
    if (Number.isFinite(lv.sl)) specs.push({ key: "SL", price: lv.sl, color: c.sl, style: 2, width: 2, title: `SL ${fmtPx(lv.sl)}` });
    return specs;
  }

  function destroyLW() {
    if (lwChart) {
      try { lwChart.remove(); } catch (_err) { /* ignore teardown error */ }
      lwChart = null;
      lwCandle = null;
      lwVol = null;
      lwLines = [];
      lwLastTf = null;
    }
  }

  function updateHUD(bar, sym, tf) {
    const hud = document.getElementById("ohlc-hud");
    if (!hud || !bar) return;
    const chg = bar.o > 0 ? ((bar.c - bar.o) / bar.o) * 100 : 0;
    const cls = bar.c >= bar.o ? "ok" : "bad";
    const tStr = typeof bar.t === "string" ? bar.t : fmtLabel(bar.t) + " WIB";
    hud.innerHTML = `<span class="mono"><b>${sym}</b> [${tf.toUpperCase()}] ${tStr} | O:${fmtPx(bar.o)} H:${fmtPx(bar.h)} L:${fmtPx(bar.l)} <span class="${cls}">C:${fmtPx(bar.c)} (${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%)</span> | Vol:${Math.round(bar.v || 0).toLocaleString("id-ID")}</span>`;
  }

  function renderLightweight(mount, bars, lv, sym, tf) {
    const c = palette();
    const w = mount.clientWidth || 640;
    const h = mount.clientHeight || 420;
    if (lwChart && lwLastTf !== tf) {
      destroyLW();
    }
    if (!lwChart) {
      destroyLW();
      mount.innerHTML = "";
      lwLastTf = tf;
      lwChart = window.LightweightCharts.createChart(mount, {
        width: w,
        height: h,
        layout: { background: { color: c.bg }, textColor: c.text },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        crosshair: { mode: 1 },
        rightPriceScale: { borderColor: c.grid },
        timeScale: { borderColor: c.grid, timeVisible: tf === "1h", secondsVisible: false },
        localization: { priceFormatter: fmtPx },
      });
      lwCandle = lwChart.addCandlestickSeries({
        upColor: c.up, downColor: c.dn, borderVisible: false, wickUpColor: c.up, wickDownColor: c.dn,
      });
      lwVol = lwChart.addHistogramSeries({
        priceFormat: { type: "volume" }, priceScaleId: "",
      });
      lwVol.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
      lwChart.subscribeCrosshairMove(param => {
        if (!param || !param.seriesData) return;
        const d = param.seriesData.get(lwCandle);
        if (d) {
          const match = bars.find(b => b.t === param.time);
          updateHUD({ t: param.time, o: d.open, h: d.high, l: d.low, c: d.close, v: match ? match.v : 0 }, sym, tf);
        }
      });
    } else {
      lwChart.applyOptions({
        width: w, height: h,
        layout: { background: { color: c.bg }, textColor: c.text },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        rightPriceScale: { borderColor: c.grid },
        timeScale: { borderColor: c.grid, timeVisible: tf === "1h" },
      });
    }

    lwCandle.setData(bars.map(b => ({ time: b.t, open: b.o, high: b.h, low: b.l, close: b.c })));
    lwVol.setData(bars.map(b => ({ time: b.t, value: b.v || 0, color: b.c >= b.o ? "rgba(8,153,129,0.35)" : "rgba(242,54,69,0.35)" })));
    for (const ln of lwLines) {
      try { lwCandle.removePriceLine(ln); } catch (_err) { /* ignore */ }
    }
    lwLines = buildPriceSpecs(lv, c).map(s => lwCandle.createPriceLine({
      price: s.price, color: s.color, lineWidth: s.width, lineStyle: s.style, axisLabelVisible: true, title: s.key,
    }));
    lwChart.timeScale().fitContent();
    if (bars.length) updateHUD(bars[bars.length - 1], sym, tf);
  }

  function drawCanvas(canvas, hoverIdx) {
    if (!canvasState) return;
    const { bars, lv, sym, tf } = canvasState;
    const c = palette();
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, Math.floor(rect.width || 640));
    const h = Math.max(260, Math.floor(rect.height || 420));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, w, h);

    if (!bars.length) {
      ctx.fillStyle = c.text;
      ctx.font = "12px sans-serif";
      ctx.fillText("Data OHLCV tidak tersedia untuk " + sym, 20, h / 2);
      return;
    }

    const padL = 8, padR = 78, padT = 18, padB = 26;
    const plotW = w - padL - padR;
    const innerH = h - padT - padB;
    const priceH = Math.floor(innerH * 0.77);
    const volTop = padT + priceH + 8;
    const volH = innerH - priceH - 8;

    let minP = Infinity, maxP = -Infinity, maxV = 1;
    for (const b of bars) {
      if (b.l < minP) minP = b.l;
      if (b.h > maxP) maxP = b.h;
      if ((b.v || 0) > maxV) maxV = b.v;
    }
    if (lv) {
      for (const p of [lv.sl, lv.entry, lv.bep, lv.tp1, lv.tp2]) {
        if (Number.isFinite(p) && p > 0) {
          if (p < minP) minP = p;
          if (p > maxP) maxP = p;
        }
      }
    }
    const span = Math.max(1, maxP - minP);
    minP = Math.max(0, minP - span * 0.06);
    maxP = maxP + span * 0.06;
    const yP = p => padT + ((maxP - p) / (maxP - minP)) * priceH;
    const step = plotW / bars.length;
    const bw = Math.max(1.8, Math.min(10, step * 0.66));

    // Horizontal grid
    ctx.font = "10.5px ui-monospace, Menlo, monospace";
    ctx.strokeStyle = c.grid;
    ctx.lineWidth = 1;
    for (let i = 0; i <= 5; i++) {
      const val = minP + ((maxP - minP) * i) / 5;
      const y = Math.round(yP(val)) + 0.5;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.fillStyle = c.text;
      ctx.fillText(fmtPx(val), padL + plotW + 6, y + 3.5);
    }

    // Shaded Reward & Risk zones (TradingView Long Position style)
    if (lv && Number.isFinite(lv.entry)) {
      const ye = yP(lv.entry);
      const topTarget = Number.isFinite(lv.tp2) ? lv.tp2 : lv.tp1;
      if (Number.isFinite(topTarget) && topTarget > lv.entry) {
        const yt = yP(topTarget);
        ctx.fillStyle = c.tpFill;
        ctx.fillRect(padL, yt, plotW, ye - yt);
      }
      if (Number.isFinite(lv.sl) && lv.sl < lv.entry) {
        const ys = yP(lv.sl);
        ctx.fillStyle = c.slFill;
        ctx.fillRect(padL, ye, plotW, ys - ye);
      }
    }

    // Volume bars & candles
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const cx = padL + i * step + step / 2;
      const up = b.c >= b.o;
      const vh = Math.max(1, ((b.v || 0) / maxV) * volH);
      ctx.fillStyle = up ? "rgba(8,153,129,0.30)" : "rgba(242,54,69,0.30)";
      ctx.fillRect(cx - bw / 2, volTop + volH - vh, bw, vh);

      const col = up ? c.up : c.dn;
      ctx.strokeStyle = col;
      ctx.fillStyle = col;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(cx, yP(b.h));
      ctx.lineTo(cx, yP(b.l));
      ctx.stroke();
      const yo = yP(b.o), yc = yP(b.c);
      ctx.fillRect(cx - bw / 2, Math.min(yo, yc), bw, Math.max(1.2, Math.abs(yc - yo)));
    }

    // Price lines & right axis pill labels
    const specs = buildPriceSpecs(lv, c);
    for (const s of specs) {
      const y = Math.round(yP(s.price)) + 0.5;
      ctx.save();
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width;
      if (s.style === 2) ctx.setLineDash([5, 4]);
      else if (s.style === 3) ctx.setLineDash([2, 3]);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = s.color;
      ctx.fillRect(padL + plotW + 2, y - 8, padR - 4, 16);
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 9.5px ui-monospace, Menlo, monospace";
      ctx.fillText(`${s.key} ${fmtPx(s.price)}`, padL + plotW + 5, y + 3);
    }

    // X-axis labels
    ctx.fillStyle = c.text;
    ctx.font = "10px ui-monospace, Menlo, monospace";
    const ticks = 5;
    for (let i = 0; i < ticks; i++) {
      const idx = Math.round((i * (bars.length - 1)) / Math.max(1, ticks - 1));
      const cx = padL + idx * step + step / 2;
      ctx.textAlign = i === 0 ? "left" : i === ticks - 1 ? "right" : "center";
      ctx.fillText(fmtLabel(bars[idx].t), cx, h - 8);
    }
    ctx.textAlign = "left";

    // Crosshair
    if (hoverIdx !== null && bars[hoverIdx]) {
      const b = bars[hoverIdx];
      const cx = Math.round(padL + hoverIdx * step + step / 2) + 0.5;
      const cy = Math.round(yP(b.c)) + 0.5;
      ctx.save();
      ctx.strokeStyle = c.cross;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(cx, padT); ctx.lineTo(cx, volTop + volH);
      ctx.moveTo(padL, cy); ctx.lineTo(padL + plotW, cy);
      ctx.stroke();
      ctx.restore();
      updateHUD(b, sym, tf);
    } else {
      updateHUD(bars[bars.length - 1], sym, tf);
    }
  }

  function bindCanvasHover(canvas) {
    if (canvas.dataset.bound) return;
    canvas.dataset.bound = "1";
    canvas.addEventListener("pointermove", e => {
      if (!canvasState || !canvasState.bars.length) return;
      const rect = canvas.getBoundingClientRect();
      const plotW = Math.max(100, rect.width - 86);
      const rel = e.clientX - rect.left - 8;
      if (rel < 0 || rel > plotW) { drawCanvas(canvas, null); return; }
      const idx = Math.max(0, Math.min(canvasState.bars.length - 1, Math.floor((rel / plotW) * canvasState.bars.length)));
      drawCanvas(canvas, idx);
    });
    canvas.addEventListener("pointerleave", () => drawCanvas(canvas, null));
  }

  window.HKChart = {
    render(opts) {
      const { mode, bars, levels, symbol, tf } = opts;
      const mount = document.getElementById("chart-mount");
      const canvas = document.getElementById("chart-canvas");
      const iframe = document.getElementById("tv-iframe");
      const engineBadge = document.getElementById("chart-engine-badge");

      if (mode === "tv_embed") {
        destroyLW();
        mount.classList.add("hidden");
        canvas.classList.add("hidden");
        iframe.classList.remove("hidden");
        const tvInt = tf === "1h" ? "60" : "D";
        const theme = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
        const src = `https://www.tradingview.com/widgetembed/?symbol=IDX%3A${encodeURIComponent(symbol)}&interval=${tvInt}&theme=${theme}&style=1&locale=id&hide_side_toolbar=0&allow_symbol_change=1&saveimage=0`;
        if (iframe.dataset.src !== src) { iframe.src = src; iframe.dataset.src = src; }
        if (engineBadge) engineBadge.textContent = "TradingView Embed";
        return;
      }

      iframe.classList.add("hidden");
      const hasLW = typeof window.LightweightCharts !== "undefined" && typeof window.LightweightCharts.createChart === "function";
      if (hasLW && mode !== "canvas") {
        canvas.classList.add("hidden");
        mount.classList.remove("hidden");
        renderLightweight(mount, bars, levels, symbol, tf);
        if (engineBadge) engineBadge.textContent = "TV Lightweight Charts";
      } else {
        destroyLW();
        mount.classList.add("hidden");
        canvas.classList.remove("hidden");
        canvasState = { bars, lv: levels, sym: symbol, tf };
        bindCanvasHover(canvas);
        drawCanvas(canvas, null);
        if (engineBadge) engineBadge.textContent = "Canvas TradingView-Style";
      }
    },
    resize() {
      if (lwChart) {
        const m = document.getElementById("chart-mount");
        if (m && m.clientWidth > 0) lwChart.applyOptions({ width: m.clientWidth, height: m.clientHeight });
      }
      const c = document.getElementById("chart-canvas");
      if (c && !c.classList.contains("hidden")) drawCanvas(c, null);
    },
  };
  window.addEventListener("resize", () => window.HKChart.resize());
})();
