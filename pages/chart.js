(function () {
  "use strict";

  let lwChart = null;
  let lwCandle = null;
  let lwVol = null;
  let lwLines = [];
  let lwLastTf = null;
  let lwMeta = { bars: [], sym: "", tf: "1d" };
  let canvasState = null;

  function palette() {
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    return dark
      ? {
          bg: "#131f2e", grid: "#223349", text: "#9cb0c7",
          up: "#3dd39c", dn: "#f98279", entry: "#6ba4f5",
          tp1: "#3dd39c", tp2: "#10b981", sl: "#f98279", bep: "#f5b951",
          cross: "#8096b0", tpFill: "rgba(61,211,156,0.10)", slFill: "rgba(249,130,121,0.10)",
          volUp: "rgba(61,211,156,0.34)", volDn: "rgba(249,130,121,0.34)",
        }
      : {
          bg: "#ffffff", grid: "#e6ecf2", text: "#52657c",
          up: "#00875a", dn: "#c22e24", entry: "#0f2a54",
          tp1: "#00875a", tp2: "#006644", sl: "#c22e24", bep: "#b46509",
          cross: "#6b7d93", tpFill: "rgba(0,135,90,0.08)", slFill: "rgba(194,46,36,0.08)",
          volUp: "rgba(0,135,90,0.28)", volDn: "rgba(194,46,36,0.28)",
        };
  }

  const fmtPx = v => Number.isFinite(v) ? Math.round(v).toLocaleString("id-ID") : "-";

  function fmtLabel(t) {
    if (typeof t === "string") return t.slice(5);
    const d = new Date(t * 1000);
    return `${String(d.getUTCDate()).padStart(2, "0")}/${String(d.getUTCMonth() + 1).padStart(2, "0")} ${String(d.getUTCHours()).padStart(2, "0")}:00`;
  }

  function buildPriceSpecs(lv, c) {
    if (!lv) return [];
    const specs = [];
    if (Number.isFinite(lv.tp2)) specs.push({ key: "Target 2", price: lv.tp2, color: c.tp2, style: 0, width: 1 });
    if (Number.isFinite(lv.tp1)) specs.push({ key: "Target 1", price: lv.tp1, color: c.tp1, style: 2, width: 2 });
    if (Number.isFinite(lv.bep)) specs.push({ key: "Impas", price: lv.bep, color: c.bep, style: 3, width: 1 });
    if (Number.isFinite(lv.entry)) specs.push({ key: "Beli", price: lv.entry, color: c.entry, style: 0, width: 2 });
    if (Number.isFinite(lv.sl)) specs.push({ key: "Batas Rugi", price: lv.sl, color: c.sl, style: 2, width: 2 });
    return specs;
  }

  function destroyLW() {
    if (lwChart) {
      try { lwChart.remove(); } catch (_err) { /* ignore */ }
      lwChart = null; lwCandle = null; lwVol = null; lwLines = []; lwLastTf = null;
    }
  }

  function updateHUD(bar, sym, tf) {
    const hud = document.getElementById("ohlc-hud");
    if (!hud || !bar) return;
    const chg = bar.o > 0 ? ((bar.c - bar.o) / bar.o) * 100 : 0;
    const cls = bar.c >= bar.o ? "gain" : "loss";
    const tStr = typeof bar.t === "string" ? bar.t : fmtLabel(bar.t) + " WIB";
    const tfLbl = tf === "1h" ? "Per Jam" : "Harian";
    hud.innerHTML = `<span class="mono"><b>${sym}</b> (${tfLbl}) ${tStr} | Buka:${fmtPx(bar.o)} Tinggi:${fmtPx(bar.h)} Rendah:${fmtPx(bar.l)} <span class="${cls}">Tutup:${fmtPx(bar.c)} (${chg >= 0 ? "+" : ""}${chg.toFixed(2).replace(".", ",")}%)</span> | Vol:${Math.round(bar.v || 0).toLocaleString("id-ID")}</span>`;
  }

  function renderLightweight(mount, bars, lv, sym, tf) {
    const c = palette();
    const w = mount.clientWidth || 640;
    const h = mount.clientHeight || 430;
    if (lwChart && lwLastTf !== tf) destroyLW();
    if (!lwChart) {
      mount.innerHTML = "";
      lwLastTf = tf;
      lwChart = window.LightweightCharts.createChart(mount, {
        width: w, height: h,
        layout: { background: { color: c.bg }, textColor: c.text, fontFamily: "IBM Plex Mono, monospace" },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        crosshair: { mode: 1 },
        rightPriceScale: { borderColor: c.grid },
        timeScale: { borderColor: c.grid, timeVisible: tf === "1h", secondsVisible: false },
        localization: { priceFormatter: fmtPx },
      });
      lwCandle = lwChart.addCandlestickSeries({
        upColor: c.up, downColor: c.dn, borderVisible: false, wickUpColor: c.up, wickDownColor: c.dn,
      });
      lwVol = lwChart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "" });
      lwVol.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
      lwChart.subscribeCrosshairMove(param => {
        if (!param || !param.seriesData) return;
        const d = param.seriesData.get(lwCandle);
        if (d) {
          const match = lwMeta.bars.find(b => b.t === param.time);
          updateHUD({ t: param.time, o: d.open, h: d.high, l: d.low, c: d.close, v: match ? match.v : 0 }, lwMeta.sym, lwMeta.tf);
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
      lwCandle.applyOptions({ upColor: c.up, downColor: c.dn, wickUpColor: c.up, wickDownColor: c.dn });
    }

    lwMeta = { bars, sym, tf };
    lwCandle.setData(bars.map(b => ({ time: b.t, open: b.o, high: b.h, low: b.l, close: b.c })));
    lwVol.setData(bars.map(b => ({ time: b.t, value: b.v || 0, color: b.c >= b.o ? c.volUp : c.volDn })));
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
    const w = Math.max(280, Math.floor(rect.width || 640));
    const h = Math.max(240, Math.floor(rect.height || 430));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) { canvas.width = w * dpr; canvas.height = h * dpr; }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = c.bg; ctx.fillRect(0, 0, w, h);

    if (!bars.length) {
      ctx.fillStyle = c.text; ctx.font = "12px Plus Jakarta Sans, sans-serif";
      ctx.fillText("Data grafik belum tersedia untuk " + sym, 20, h / 2);
      return;
    }

    const padL = 8, padR = 86, padT = 16, padB = 26;
    const plotW = w - padL - padR, innerH = h - padT - padB;
    const priceH = Math.floor(innerH * 0.77), volTop = padT + priceH + 8, volH = innerH - priceH - 8;

    let minP = Infinity, maxP = -Infinity, maxV = 1;
    for (const b of bars) { minP = Math.min(minP, b.l); maxP = Math.max(maxP, b.h); maxV = Math.max(maxV, b.v || 0); }
    if (lv) for (const p of [lv.sl, lv.entry, lv.bep, lv.tp1, lv.tp2]) if (Number.isFinite(p) && p > 0) { minP = Math.min(minP, p); maxP = Math.max(maxP, p); }
    const span = Math.max(1, maxP - minP);
    minP = Math.max(0, minP - span * 0.07); maxP += span * 0.07;
    const yP = p => padT + ((maxP - p) / (maxP - minP)) * priceH;
    const step = plotW / bars.length, bw = Math.max(1.8, Math.min(10, step * 0.66));

    ctx.font = "10.5px IBM Plex Mono, monospace";
    for (let i = 0; i <= 5; i++) {
      const val = minP + ((maxP - minP) * i) / 5;
      const y = Math.round(yP(val)) + 0.5;
      ctx.strokeStyle = c.grid; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
      ctx.fillStyle = c.text; ctx.fillText(fmtPx(val), padL + plotW + 6, y + 3.5);
    }

    if (lv && Number.isFinite(lv.entry)) {
      const ye = yP(lv.entry), topT = Number.isFinite(lv.tp2) ? lv.tp2 : lv.tp1;
      if (Number.isFinite(topT) && topT > lv.entry) { ctx.fillStyle = c.tpFill; ctx.fillRect(padL, yP(topT), plotW, ye - yP(topT)); }
      if (Number.isFinite(lv.sl) && lv.sl < lv.entry) { ctx.fillStyle = c.slFill; ctx.fillRect(padL, ye, plotW, yP(lv.sl) - ye); }
    }

    for (let i = 0; i < bars.length; i++) {
      const b = bars[i], cx = padL + i * step + step / 2, up = b.c >= b.o;
      const vh = Math.max(1, ((b.v || 0) / maxV) * volH);
      ctx.fillStyle = up ? c.volUp : c.volDn;
      ctx.fillRect(cx - bw / 2, volTop + volH - vh, bw, vh);
      const col = up ? c.up : c.dn;
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(cx, yP(b.h)); ctx.lineTo(cx, yP(b.l)); ctx.stroke();
      ctx.fillRect(cx - bw / 2, Math.min(yP(b.o), yP(b.c)), bw, Math.max(1.2, Math.abs(yP(b.c) - yP(b.o))));
    }

    for (const s of buildPriceSpecs(lv, c)) {
      const y = Math.round(yP(s.price)) + 0.5;
      ctx.save(); ctx.strokeStyle = s.color; ctx.lineWidth = s.width;
      if (s.style === 2) ctx.setLineDash([5, 4]); else if (s.style === 3) ctx.setLineDash([2, 3]);
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke(); ctx.restore();
      ctx.fillStyle = s.color; ctx.fillRect(padL + plotW + 2, y - 8, padR - 4, 16);
      ctx.fillStyle = "#ffffff"; ctx.font = "700 9.5px IBM Plex Mono, monospace";
      ctx.fillText(fmtPx(s.price), padL + plotW + 6, y + 3);
    }

    ctx.fillStyle = c.text; ctx.font = "10px IBM Plex Mono, monospace";
    for (let i = 0; i < 5; i++) {
      const idx = Math.round((i * (bars.length - 1)) / 4);
      ctx.textAlign = i === 0 ? "left" : i === 4 ? "right" : "center";
      ctx.fillText(fmtLabel(bars[idx].t), padL + idx * step + step / 2, h - 8);
    }
    ctx.textAlign = "left";

    if (hoverIdx !== null && bars[hoverIdx]) {
      const b = bars[hoverIdx], cx = Math.round(padL + hoverIdx * step + step / 2) + 0.5;
      ctx.save(); ctx.strokeStyle = c.cross; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(cx, padT); ctx.lineTo(cx, volTop + volH); ctx.stroke(); ctx.restore();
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
      const rel = e.clientX - rect.left - 8, plotW = Math.max(80, rect.width - 94);
      if (rel < 0 || rel > plotW) { drawCanvas(canvas, null); return; }
      drawCanvas(canvas, Math.max(0, Math.min(canvasState.bars.length - 1, Math.floor((rel / plotW) * canvasState.bars.length))));
    });
    canvas.addEventListener("pointerleave", () => drawCanvas(canvas, null));
  }

  window.HKChart = {
    render(opts) {
      const { mode, bars, levels, symbol, tf } = opts;
      const mount = document.getElementById("chart-mount");
      const canvas = document.getElementById("chart-canvas");
      const iframe = document.getElementById("tv-iframe");
      if (mode === "tv_embed") {
        destroyLW();
        mount.classList.add("hidden"); canvas.classList.add("hidden"); iframe.classList.remove("hidden");
        const theme = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
        const src = `https://www.tradingview.com/widgetembed/?symbol=IDX%3A${encodeURIComponent(symbol)}&interval=${tf === "1h" ? "60" : "D"}&theme=${theme}&style=1&locale=id&hide_side_toolbar=0&allow_symbol_change=1&saveimage=0`;
        if (iframe.dataset.src !== src) { iframe.src = src; iframe.dataset.src = src; }
        return;
      }
      iframe.classList.add("hidden");
      const hasLW = typeof window.LightweightCharts !== "undefined" && typeof window.LightweightCharts.createChart === "function";
      if (hasLW && mode !== "canvas") {
        canvas.classList.add("hidden"); mount.classList.remove("hidden");
        renderLightweight(mount, bars, levels, symbol, tf);
      } else {
        destroyLW();
        mount.classList.add("hidden"); canvas.classList.remove("hidden");
        canvasState = { bars, lv: levels, sym: symbol, tf };
        bindCanvasHover(canvas); drawCanvas(canvas, null);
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
})();
