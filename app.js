(function () {
  "use strict";

  const DATA_URL = "./data/portfolio_state.json";
  const SVG_NS = "http://www.w3.org/2000/svg";

  let state = null;
  let activeTimeframe = "ALL";
  let sortKey = "alpha_pct";
  let sortDir = "desc";

  function fmtPct(val, withSign = true) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const num = Number(val);
    const sign = withSign && num > 0 ? "+" : "";
    return `${sign}${num.toFixed(2)}%`;
  }

  function fmtPrice(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return Number(val).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function signalClass(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "neutral";
    const num = Number(val);
    if (num > 0) return "pos";
    if (num < 0) return "neg";
    return "neutral";
  }

  function createSvgEl(tag, attrs = {}) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      el.setAttribute(k, String(v));
    }
    return el;
  }

  function renderHeader(data) {
    document.getElementById("universe-label").textContent = data.universe || "NIFTY 500";
    const bench = data.benchmark || {};
    document.getElementById("bench-close-meta").textContent =
      bench.last_close != null ? `${fmtPrice(bench.last_close)} (${bench.last_date || "—"})` : "—";
    document.getElementById("updated-at-meta").textContent = data.updated_at_ist || "—";
  }

  function renderKpis(data) {
    const s = data.summary || {};
    const active = Boolean(s.portfolio_active);

    const kpiPort = document.getElementById("kpi-portfolio-return");
    const kpiPortSub = document.getElementById("kpi-portfolio-sub");
    const kpiBench = document.getElementById("kpi-bench-return");
    const kpiBenchSub = document.getElementById("kpi-bench-sub");
    const kpiAlpha = document.getElementById("kpi-net-alpha");
    const kpiMaxDd = document.getElementById("kpi-max-dd");
    const kpiWinRate = document.getElementById("kpi-win-rate");

    if (!active) {
      kpiPort.textContent = "0.00%";
      kpiPort.className = "kpi-value tabular neutral";
      kpiPortSub.textContent = "100% CASH // 0 HOLDINGS";

      const series = data.chart_series || [];
      const bench30d = series.length ? series[series.length - 1].benchmark_return_pct : 0.0;
      kpiBench.textContent = fmtPct(bench30d);
      kpiBench.className = `kpi-value tabular ${signalClass(bench30d)}`;
      kpiBenchSub.textContent = "30D WINDOW (^CRSLDX)";

      kpiAlpha.textContent = "—";
      kpiAlpha.className = "kpi-value tabular neutral";

      kpiMaxDd.textContent = `${fmtPct(s.max_drawdown_pct, false)} / ${fmtPct(s.benchmark_max_drawdown_pct, false)}`;
      kpiMaxDd.className = "kpi-value tabular neutral";
      kpiWinRate.textContent = "PORTFOLIO DD / NIFTY 500 DD";
      return;
    }

    kpiPort.textContent = fmtPct(s.portfolio_return_pct);
    kpiPort.className = `kpi-value tabular ${signalClass(s.portfolio_return_pct)}`;
    kpiPortSub.textContent = `${s.holdings_count} ACTIVE POSITION${s.holdings_count === 1 ? "" : "S"}`;

    kpiBench.textContent = fmtPct(s.benchmark_matched_return_pct);
    kpiBench.className = `kpi-value tabular ${signalClass(s.benchmark_matched_return_pct)}`;
    kpiBenchSub.textContent = "DATE-MATCHED ^CRSLDX";

    kpiAlpha.textContent = fmtPct(s.net_alpha_pct);
    kpiAlpha.className = `kpi-value tabular ${signalClass(s.net_alpha_pct)}`;

    kpiMaxDd.textContent = `${fmtPct(s.max_drawdown_pct, false)}`;
    kpiMaxDd.className = `kpi-value tabular ${s.max_drawdown_pct < 0 ? "neg" : "neutral"}`;
    const winRate =
      s.holdings_count > 0
        ? Math.round((Number(s.beating_benchmark_count || 0) / s.holdings_count) * 100)
        : 0;
    kpiWinRate.textContent = `BENCH DD ${fmtPct(s.benchmark_max_drawdown_pct, false)} // WIN ${s.beating_benchmark_count || 0}/${s.holdings_count} (${winRate}%)`;
  }

  function filterAndRebaseSeries(rawSeries, timeframe) {
    if (!rawSeries || rawSeries.length === 0) return [];
    if (timeframe === "ALL") return rawSeries.map((d) => ({ ...d }));

    const lastDate = new Date(rawSeries[rawSeries.length - 1].date + "T00:00:00");
    let cutoff = new Date(lastDate);

    if (timeframe === "1M") cutoff.setMonth(cutoff.getMonth() - 1);
    else if (timeframe === "3M") cutoff.setMonth(cutoff.getMonth() - 3);
    else if (timeframe === "6M") cutoff.setMonth(cutoff.getMonth() - 6);
    else if (timeframe === "YTD") cutoff = new Date(lastDate.getFullYear(), 0, 1);

    const sliced = rawSeries.filter((d) => new Date(d.date + "T00:00:00") >= cutoff);
    const series = sliced.length >= 2 ? sliced : rawSeries.slice(-2);

    const pBase = 1 + Number(series[0].portfolio_return_pct) / 100;
    const bBase = 1 + Number(series[0].benchmark_return_pct) / 100;

    let pPeak = 100;
    let bPeak = 100;

    return series.map((pt) => {
      const pIdx = ((1 + Number(pt.portfolio_return_pct) / 100) / pBase) * 100;
      const bIdx = ((1 + Number(pt.benchmark_return_pct) / 100) / bBase) * 100;

      pPeak = Math.max(pPeak, pIdx);
      bPeak = Math.max(bPeak, bIdx);

      const pRet = Number((pIdx - 100).toFixed(2));
      const bRet = Number((bIdx - 100).toFixed(2));
      const pDd = Number((((pIdx - pPeak) / pPeak) * 100).toFixed(2));
      const bDd = Number((((bIdx - bPeak) / bPeak) * 100).toFixed(2));

      return {
        date: pt.date,
        portfolio_return_pct: pRet,
        benchmark_return_pct: bRet,
        alpha_pct: Number((pRet - bRet).toFixed(2)),
        portfolio_drawdown_pct: pDd,
        benchmark_drawdown_pct: bDd,
      };
    });
  }

  function renderCharts(series) {
    const eqSvg = document.getElementById("equity-svg");
    const ddSvg = document.getElementById("drawdown-svg");
    const eqWrap = document.getElementById("equity-chart-wrap");
    const ddWrap = document.getElementById("drawdown-chart-wrap");

    eqSvg.innerHTML = "";
    ddSvg.innerHTML = "";

    if (!series || series.length === 0) return;

    const width = Math.max(eqWrap.clientWidth || 800, 320);
    const eqH = eqWrap.clientHeight || 260;
    const ddH = ddWrap.clientHeight || 130;
    const pad = { top: 14, right: 56, bottom: 24, left: 10 };
    const plotW = width - pad.left - pad.right;

    eqSvg.setAttribute("viewBox", `0 0 ${width} ${eqH}`);
    ddSvg.setAttribute("viewBox", `0 0 ${width} ${ddH}`);

    const n = series.length;
    const xAt = (i) => (n === 1 ? pad.left + plotW / 2 : pad.left + (i / (n - 1)) * plotW);

    // --- Equity Curve ---
    const eqVals = series.flatMap((d) => [d.portfolio_return_pct, d.benchmark_return_pct, 0]);
    let eqMin = Math.min(...eqVals);
    let eqMax = Math.max(...eqVals);
    if (eqMin === eqMax) {
      eqMin -= 1;
      eqMax += 1;
    } else {
      const span = eqMax - eqMin;
      eqMin -= span * 0.1;
      eqMax += span * 0.1;
    }
    const eqPlotH = eqH - pad.top - pad.bottom;
    const yEq = (v) => pad.top + ((eqMax - v) / (eqMax - eqMin)) * eqPlotH;

    // Gridlines + right axis labels
    const eqTicks = 4;
    for (let t = 0; t <= eqTicks; t++) {
      const val = eqMin + ((eqMax - eqMin) * t) / eqTicks;
      const y = yEq(val);
      eqSvg.appendChild(
        createSvgEl("line", {
          x1: pad.left,
          x2: width - pad.right,
          y1: y,
          y2: y,
          stroke: "#161616",
          "stroke-width": 1,
        })
      );
      const lbl = createSvgEl("text", {
        x: width - pad.right + 6,
        y: y + 3,
        fill: "#666666",
        "font-size": 10,
        "font-family": "Inter, sans-serif",
      });
      lbl.textContent = `${val > 0 ? "+" : ""}${val.toFixed(1)}%`;
      eqSvg.appendChild(lbl);
    }

    // 0% baseline
    const yZero = yEq(0);
    eqSvg.appendChild(
      createSvgEl("line", {
        x1: pad.left,
        x2: width - pad.right,
        y1: yZero,
        y2: yZero,
        stroke: "#2C2C2C",
        "stroke-width": 1,
        "stroke-dasharray": "3,3",
      })
    );

    const benchPath = series
      .map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(2)},${yEq(d.benchmark_return_pct).toFixed(2)}`)
      .join(" ");
    const portPath = series
      .map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(2)},${yEq(d.portfolio_return_pct).toFixed(2)}`)
      .join(" ");

    eqSvg.appendChild(
      createSvgEl("path", {
        d: benchPath,
        fill: "none",
        stroke: "#666666",
        "stroke-width": 1.5,
      })
    );
    eqSvg.appendChild(
      createSvgEl("path", {
        d: portPath,
        fill: "none",
        stroke: "#FFFFFF",
        "stroke-width": 2,
      })
    );

    // X-axis date labels (start, mid, end)
    const labelIndices = n >= 3 ? [0, Math.floor((n - 1) / 2), n - 1] : [0, n - 1];
    labelIndices.forEach((idx, pos) => {
      const lbl = createSvgEl("text", {
        x: xAt(idx),
        y: eqH - 6,
        fill: "#666666",
        "font-size": 10,
        "text-anchor": pos === 0 ? "start" : pos === labelIndices.length - 1 ? "end" : "middle",
        "font-family": "Inter, sans-serif",
      });
      lbl.textContent = series[idx].date;
      eqSvg.appendChild(lbl);
    });

    // --- Underwater Drawdown ---
    const ddVals = series.flatMap((d) => [d.portfolio_drawdown_pct, d.benchmark_drawdown_pct, 0]);
    let ddMin = Math.min(...ddVals);
    if (ddMin === 0) ddMin = -1;
    else ddMin *= 1.1;
    const ddMax = 0;
    const ddPlotH = ddH - pad.top - pad.bottom;
    const yDd = (v) => pad.top + ((ddMax - v) / (ddMax - ddMin)) * ddPlotH;

    [0, ddMin / 2, ddMin].forEach((val) => {
      const y = yDd(val);
      ddSvg.appendChild(
        createSvgEl("line", {
          x1: pad.left,
          x2: width - pad.right,
          y1: y,
          y2: y,
          stroke: val === 0 ? "#2C2C2C" : "#161616",
          "stroke-width": 1,
        })
      );
      const lbl = createSvgEl("text", {
        x: width - pad.right + 6,
        y: y + 3,
        fill: "#666666",
        "font-size": 10,
        "font-family": "Inter, sans-serif",
      });
      lbl.textContent = `${val.toFixed(1)}%`;
      ddSvg.appendChild(lbl);
    });

    const ddAreaPts = [
      `M${xAt(0).toFixed(2)},${yDd(0).toFixed(2)}`,
      ...series.map((d, i) => `L${xAt(i).toFixed(2)},${yDd(d.portfolio_drawdown_pct).toFixed(2)}`),
      `L${xAt(n - 1).toFixed(2)},${yDd(0).toFixed(2)}`,
      "Z",
    ].join(" ");

    ddSvg.appendChild(
      createSvgEl("path", {
        d: ddAreaPts,
        fill: "rgba(239, 68, 68, 0.14)",
        stroke: "none",
      })
    );

    const ddBenchPath = series
      .map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(2)},${yDd(d.benchmark_drawdown_pct).toFixed(2)}`)
      .join(" ");
    const ddPortPath = series
      .map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(2)},${yDd(d.portfolio_drawdown_pct).toFixed(2)}`)
      .join(" ");

    ddSvg.appendChild(
      createSvgEl("path", {
        d: ddBenchPath,
        fill: "none",
        stroke: "#666666",
        "stroke-width": 1.25,
      })
    );
    ddSvg.appendChild(
      createSvgEl("path", {
        d: ddPortPath,
        fill: "none",
        stroke: "#EF4444",
        "stroke-width": 1.75,
      })
    );

    // Crosshair lines & dots
    const eqCross = createSvgEl("line", {
      y1: pad.top,
      y2: eqH - pad.bottom,
      stroke: "#444444",
      "stroke-width": 1,
      visibility: "hidden",
    });
    const ddCross = createSvgEl("line", {
      y1: pad.top,
      y2: ddH - pad.bottom,
      stroke: "#444444",
      "stroke-width": 1,
      visibility: "hidden",
    });
    const eqDotP = createSvgEl("circle", { r: 3.5, fill: "#FFFFFF", visibility: "hidden" });
    const eqDotB = createSvgEl("circle", { r: 3, fill: "#666666", visibility: "hidden" });

    eqSvg.appendChild(eqCross);
    eqSvg.appendChild(eqDotB);
    eqSvg.appendChild(eqDotP);
    ddSvg.appendChild(ddCross);

    const tooltip = document.getElementById("chart-tooltip");

    function handleMove(clientX, targetEl) {
      const rect = targetEl.getBoundingClientRect();
      const relX = clientX - rect.left;
      const ratio = Math.max(0, Math.min(1, (relX - pad.left) / plotW));
      const idx = Math.round(ratio * (n - 1));
      const pt = series[idx];
      const cx = xAt(idx);

      eqCross.setAttribute("x1", cx);
      eqCross.setAttribute("x2", cx);
      eqCross.setAttribute("visibility", "visible");

      ddCross.setAttribute("x1", cx);
      ddCross.setAttribute("x2", cx);
      ddCross.setAttribute("visibility", "visible");

      eqDotP.setAttribute("cx", cx);
      eqDotP.setAttribute("cy", yEq(pt.portfolio_return_pct));
      eqDotP.setAttribute("visibility", "visible");

      eqDotB.setAttribute("cx", cx);
      eqDotB.setAttribute("cy", yEq(pt.benchmark_return_pct));
      eqDotB.setAttribute("visibility", "visible");

      tooltip.hidden = false;
      tooltip.innerHTML = `
        <div class="tt-date">${pt.date}</div>
        <div class="tt-row"><span class="tt-key">PORTFOLIO</span><span class="${signalClass(pt.portfolio_return_pct)}">${fmtPct(pt.portfolio_return_pct)}</span></div>
        <div class="tt-row"><span class="tt-key">NIFTY 500</span><span class="${signalClass(pt.benchmark_return_pct)}">${fmtPct(pt.benchmark_return_pct)}</span></div>
        <div class="tt-row"><span class="tt-key">ALPHA</span><span class="${signalClass(pt.alpha_pct)}">${fmtPct(pt.alpha_pct)}</span></div>
        <div class="tt-row"><span class="tt-key">PORT DD</span><span class="${pt.portfolio_drawdown_pct < 0 ? "neg" : "neutral"}">${fmtPct(pt.portfolio_drawdown_pct, false)}</span></div>
        <div class="tt-row"><span class="tt-key">BENCH DD</span><span class="${pt.benchmark_drawdown_pct < 0 ? "neg" : "neutral"}">${fmtPct(pt.benchmark_drawdown_pct, false)}</span></div>
      `;
    }

    function handleLeave() {
      eqCross.setAttribute("visibility", "hidden");
      ddCross.setAttribute("visibility", "hidden");
      eqDotP.setAttribute("visibility", "hidden");
      eqDotB.setAttribute("visibility", "hidden");
      tooltip.hidden = true;
    }

    [eqSvg, ddSvg].forEach((svgEl) => {
      svgEl.onmousemove = (e) => handleMove(e.clientX, svgEl);
      svgEl.onmouseleave = handleLeave;
      svgEl.ontouchmove = (e) => {
        if (e.touches && e.touches[0]) handleMove(e.touches[0].clientX, svgEl);
      };
      svgEl.ontouchend = handleLeave;
    });
  }

  function buildSparklineSvg(values, returnPct) {
    if (!values || values.length < 2) return "";
    const w = 96;
    const h = 24;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const pts = values
      .map((v, i) => {
        const x = (i / (values.length - 1)) * w;
        const y = h - 2 - ((v - min) / span) * (h - 4);
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const stroke = Number(returnPct) >= 0 ? "#10B981" : "#EF4444";
    return `<svg class="spark-svg" viewBox="0 0 ${w} ${h}" aria-hidden="true"><path d="${pts}" fill="none" stroke="${stroke}" stroke-width="1.5" /></svg>`;
  }

  function renderLedger(data) {
    const holdings = data.holdings || [];
    const active = Boolean(data.summary && data.summary.portfolio_active);
    const countMeta = document.getElementById("ledger-count-meta");
    const cashBanner = document.getElementById("cash-state-banner");
    const tableWrap = document.getElementById("ledger-table-wrap");
    const tbody = document.getElementById("ledger-tbody");

    countMeta.textContent = `${holdings.length} POSITION${holdings.length === 1 ? "" : "S"}`;

    if (!active || holdings.length === 0) {
      cashBanner.hidden = false;
      tableWrap.hidden = true;
      tbody.innerHTML = "";
      return;
    }

    cashBanner.hidden = true;
    tableWrap.hidden = false;

    const sorted = [...holdings].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      let cmp = 0;
      if (typeof av === "number" && typeof bv === "number") {
        cmp = av - bv;
      } else {
        cmp = String(av).localeCompare(String(bv));
      }
      return sortDir === "asc" ? cmp : -cmp;
    });

    tbody.innerHTML = sorted
      .map(
        (h) => `
      <tr>
        <td class="sym-cell">${h.symbol}</td>
        <td class="name-cell">${h.name || "—"}</td>
        <td class="tabular">${h.buy_date || "—"}</td>
        <td class="num tabular">${fmtPrice(h.buy_price)}</td>
        <td class="num tabular">${fmtPrice(h.last_close)}</td>
        <td class="num tabular">${h.weight_pct != null ? Number(h.weight_pct).toFixed(1) + "%" : "—"}</td>
        <td class="num tabular ${signalClass(h.return_pct)}">${fmtPct(h.return_pct)}</td>
        <td class="num tabular ${signalClass(h.benchmark_return_since_buy_pct)}">${fmtPct(h.benchmark_return_since_buy_pct)}</td>
        <td class="num tabular ${signalClass(h.alpha_pct)}">${fmtPct(h.alpha_pct)}</td>
        <td class="num spark-cell">${buildSparklineSvg(h.sparkline, h.return_pct)}</td>
      </tr>
    `
      )
      .join("");
  }

  function setupInteractions() {
    document.querySelectorAll(".tf-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tf-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeTimeframe = btn.dataset.tf;
        if (state) {
          renderCharts(filterAndRebaseSeries(state.chart_series || [], activeTimeframe));
        }
      });
    });

    document.querySelectorAll(".ledger-table th.sortable").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (sortKey === key) {
          sortDir = sortDir === "asc" ? "desc" : "asc";
        } else {
          sortKey = key;
          sortDir = key === "symbol" || key === "name" || key === "buy_date" ? "asc" : "desc";
        }

        document.querySelectorAll(".ledger-table th.sortable").forEach((el) => {
          el.classList.remove("active-asc", "active-desc");
          const ind = el.querySelector(".sort-ind");
          if (ind) ind.textContent = "";
        });
        th.classList.add(sortDir === "asc" ? "active-asc" : "active-desc");
        const ind = th.querySelector(".sort-ind");
        if (ind) ind.textContent = sortDir === "asc" ? "▲" : "▼";

        if (state) renderLedger(state);
      });
    });

    window.addEventListener("resize", () => {
      if (state) {
        renderCharts(filterAndRebaseSeries(state.chart_series || [], activeTimeframe));
      }
    });
  }

  async function init() {
    setupInteractions();
    try {
      const resp = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${DATA_URL}`);
      state = await resp.json();
      renderHeader(state);
      renderKpis(state);
      renderCharts(filterAndRebaseSeries(state.chart_series || [], activeTimeframe));
      renderLedger(state);
    } catch (err) {
      const banner = document.getElementById("error-banner");
      banner.hidden = false;
      banner.textContent = `ERROR LOADING PORTFOLIO DATA: ${err.message}`;
    }
  }

  init();
})();
