(function () {
  "use strict";

  let state = null;
  let activeTimeframe = "ALL";
  let sortKey = "alpha_pct";
  let sortDir = "desc";
  let equityChart = null;
  let drawdownChart = null;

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

  function renderSparkline(values) {
    if (!Array.isArray(values) || values.length < 2) return "—";
    const w = 90;
    const h = 24;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const points = values
      .map((v, i) => {
        const x = (i / (values.length - 1)) * w;
        const y = h - 2 - ((v - min) / span) * (h - 4);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const color = values[values.length - 1] >= values[0] ? "#10B981" : "#EF4444";
    return `<svg class="spark-svg" width="90" height="24" viewBox="0 0 90 24" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="1.5" points="${points}" /></svg>`;
  }

  function formatDateDMY(isoOrDateStr) {
    if (!isoOrDateStr) return "—";
    const s = String(isoOrDateStr).trim();
    const mDateTime = s.match(/^(\d{4})-(\d{2})-(\d{2})(.*)$/);
    if (mDateTime) {
      return `${mDateTime[3]}-${mDateTime[2]}-${mDateTime[1]}${mDateTime[4]}`;
    }
    return s;
  }

  function renderHeader(data) {
    const bench = data.benchmark || {};
    document.getElementById("universe-text").textContent = data.universe || "NIFTY 500";
    document.getElementById("ticker-text").textContent = bench.ticker || "^CRSLDX";
    document.getElementById("updated-at-val").textContent = formatDateDMY(data.updated_at_ist);
    document.getElementById("bench-close-val").textContent =
      bench.last_close != null
        ? `${fmtPrice(bench.last_close)} (${formatDateDMY(bench.last_date)})`
        : "—";
  }

  function renderKpis(data) {
    const s = data.summary || {};
    const active = Boolean(s.portfolio_active);

    const kpiPort = document.getElementById("kpi-portfolio-return");
    const kpiPortSub = document.getElementById("kpi-portfolio-sub");
    const kpiBench = document.getElementById("kpi-bench-return");
    const kpiBenchSub = document.getElementById("kpi-bench-sub");
    const kpiAlpha = document.getElementById("kpi-net-alpha");
    const kpiRiskDd = document.getElementById("kpi-risk-dd");
    const kpiHitRate = document.getElementById("kpi-hit-rate");

    if (!active) {
      kpiPort.textContent = "0.00%";
      kpiPort.className = "kpi-value tabular neutral";
      kpiPortSub.textContent = "100% CASH // 0 POSITIONS";

      const series = data.chart_series || [];
      const benchRet = series.length ? series[series.length - 1].benchmark_return_pct : 0.0;
      kpiBench.textContent = fmtPct(benchRet);
      kpiBench.className = `kpi-value tabular ${signalClass(benchRet)}`;
      kpiBenchSub.textContent = "30D WINDOW (^CRSLDX)";

      kpiAlpha.textContent = "—";
      kpiAlpha.className = "kpi-value tabular neutral";

      kpiRiskDd.textContent = `Max DD: ${fmtPct(s.max_drawdown_pct, false)} vs Bench ${fmtPct(s.benchmark_max_drawdown_pct, false)}`;
      kpiRiskDd.className = "kpi-value kpi-value-sm tabular neutral";
      kpiHitRate.textContent = "Beating: 0 / 0";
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

    kpiRiskDd.textContent = `Max DD: ${fmtPct(s.max_drawdown_pct, false)} vs Bench ${fmtPct(s.benchmark_max_drawdown_pct, false)}`;
    kpiRiskDd.className = `kpi-value kpi-value-sm tabular ${Number(s.max_drawdown_pct) < 0 ? "neg" : "neutral"}`;
    kpiHitRate.textContent = `Beating: ${s.beating_benchmark_count || 0} / ${s.holdings_count}`;
  }

  function sliceAndRebase(rawSeries, timeframe) {
    if (!Array.isArray(rawSeries) || rawSeries.length === 0) return [];
    if (timeframe === "ALL") return rawSeries.map((d) => ({ ...d }));

    const lastDate = new Date(rawSeries[rawSeries.length - 1].date + "T00:00:00");
    let cutoff = new Date(lastDate);

    if (timeframe === "1M") cutoff.setMonth(cutoff.getMonth() - 1);
    else if (timeframe === "3M") cutoff.setMonth(cutoff.getMonth() - 3);
    else if (timeframe === "6M") cutoff.setMonth(cutoff.getMonth() - 6);
    else if (timeframe === "YTD") cutoff = new Date(lastDate.getFullYear(), 0, 1);

    const sliced = rawSeries.filter((d) => new Date(d.date + "T00:00:00") >= cutoff);
    const windowSeries = sliced.length >= 2 ? sliced : rawSeries.slice(-2);

    const pBase = 1 + Number(windowSeries[0].portfolio_return_pct) / 100;
    const bBase = 1 + Number(windowSeries[0].benchmark_return_pct) / 100;

    let pPeak = 100;
    let bPeak = 100;

    return windowSeries.map((pt) => {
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
    if (typeof Chart === "undefined") return;

    const labels = series.map((d) => d.date);
    const portData = series.map((d) => d.portfolio_return_pct);
    const benchData = series.map((d) => d.benchmark_return_pct);
    const alphaData = series.map((d) => d.alpha_pct);
    const portDdData = series.map((d) => d.portfolio_drawdown_pct);
    const benchDdData = series.map((d) => d.benchmark_drawdown_pct);

    const commonTooltip = {
      backgroundColor: "#000000",
      borderColor: "#333333",
      borderWidth: 1,
      cornerRadius: 0,
      titleColor: "#FFFFFF",
      bodyColor: "#FFFFFF",
      titleFont: { family: "Inter, sans-serif", size: 11, weight: "600" },
      bodyFont: { family: "Inter, sans-serif", size: 11 },
      padding: 10,
    };

    if (equityChart) equityChart.destroy();
    if (drawdownChart) drawdownChart.destroy();

    const eqCtx = document.getElementById("equityChart").getContext("2d");
    equityChart = new Chart(eqCtx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Portfolio",
            data: portData,
            borderColor: "#FFFFFF",
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            pointHoverBackgroundColor: "#FFFFFF",
            tension: 0,
          },
          {
            label: "NIFTY 500",
            data: benchData,
            borderColor: "#666666",
            borderWidth: 1.5,
            borderDash: [4, 4],
            pointRadius: 0,
            pointHoverRadius: 3,
            pointHoverBackgroundColor: "#666666",
            tension: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            ...commonTooltip,
            callbacks: {
              title: (items) => (items.length ? formatDateDMY(items[0].label) : ""),
              label: (ctx) => `${ctx.dataset.label}: ${fmtPct(ctx.parsed.y)}`,
              afterBody: (items) => {
                if (!items.length) return [];
                const idx = items[0].dataIndex;
                return [`Spread (Alpha): ${fmtPct(alphaData[idx])}`];
              },
            },
          },
        },
        scales: {
          x: {
            grid: { color: "#161616", drawBorder: false },
            ticks: {
              color: "#666666",
              maxTicksLimit: 7,
              font: { family: "Inter, sans-serif", size: 10 },
              callback: function (value) {
                return formatDateDMY(this.getLabelForValue(value));
              },
            },
          },
          y: {
            position: "right",
            grid: { color: "#161616", drawBorder: false },
            ticks: {
              color: "#666666",
              font: { family: "Inter, sans-serif", size: 10 },
              callback: (v) => `${v > 0 ? "+" : ""}${Number(v).toFixed(1)}%`,
            },
          },
        },
      },
    });

    const ddCtx = document.getElementById("drawdownChart").getContext("2d");
    drawdownChart = new Chart(ddCtx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Portfolio DD",
            data: portDdData,
            borderColor: "#EF4444",
            backgroundColor: "rgba(239, 68, 68, 0.15)",
            borderWidth: 1.5,
            fill: true,
            pointRadius: 0,
            pointHoverRadius: 3,
            tension: 0,
          },
          {
            label: "NIFTY 500 DD",
            data: benchDdData,
            borderColor: "#888888",
            backgroundColor: "rgba(136, 136, 136, 0.12)",
            borderWidth: 1.25,
            fill: true,
            pointRadius: 0,
            pointHoverRadius: 3,
            tension: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            ...commonTooltip,
            callbacks: {
              title: (items) => (items.length ? formatDateDMY(items[0].label) : ""),
              label: (ctx) => `${ctx.dataset.label}: ${fmtPct(ctx.parsed.y, false)}`,
            },
          },
        },
        scales: {
          x: {
            grid: { color: "#161616", drawBorder: false },
            ticks: {
              color: "#666666",
              maxTicksLimit: 7,
              font: { family: "Inter, sans-serif", size: 10 },
              callback: function (value) {
                return formatDateDMY(this.getLabelForValue(value));
              },
            },
          },
          y: {
            position: "right",
            max: 0,
            grid: { color: "#161616", drawBorder: false },
            ticks: {
              color: "#666666",
              maxTicksLimit: 4,
              font: { family: "Inter, sans-serif", size: 10 },
              callback: (v) => `${Number(v).toFixed(1)}%`,
            },
          },
        },
      },
    });
  }

  function renderLedger(data) {
    const holdings = data.holdings || [];
    const active = Boolean(data.summary && data.summary.portfolio_active);
    const tbody = document.getElementById("ledger-tbody");
    document.getElementById("holdings-count-tag").textContent = `(${holdings.length})`;

    if (!active || holdings.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="8" class="cash-empty-cell">
            100% CASH &mdash; NO ACTIVE POSITIONS. TRACKING NIFTY 500 BENCHMARK ONLY.
          </td>
        </tr>
      `;
      return;
    }

    const sorted = [...holdings].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      const cmp =
        typeof av === "number" && typeof bv === "number"
          ? av - bv
          : String(av).localeCompare(String(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });

    tbody.innerHTML = sorted
      .map((h) => {
        const displayBuyPrice = h.adjusted_buy_price ?? h.buy_price;
        const splitTag =
          Number(h.split_factor) > 1
            ? `<div class="stock-name">ADJ &middot; ${h.split_factor}x SPLIT</div>`
            : "";
        return `
      <tr>
        <td>
          <div class="stock-symbol">${h.symbol}</div>
          <div class="stock-name">${h.name || "—"}</div>
        </td>
        <td class="tabular">${formatDateDMY(h.buy_date)}</td>
        <td class="num tabular">
          <div>${fmtPrice(displayBuyPrice)}</div>
          ${splitTag}
        </td>
        <td class="num tabular">${fmtPrice(h.last_close)}</td>
        <td class="num spark-cell">${renderSparkline(h.sparkline)}</td>
        <td class="num tabular">${h.weight_pct != null ? Number(h.weight_pct).toFixed(1) + "%" : "—"}</td>
        <td class="num tabular ${signalClass(h.return_pct)}">${fmtPct(h.return_pct)}</td>
        <td class="num tabular ${signalClass(h.alpha_pct)}">${fmtPct(h.alpha_pct)}</td>
      </tr>
    `;
      })
      .join("");
  }

  function setupInteractions() {
    document.querySelectorAll(".tf-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tf-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeTimeframe = btn.dataset.tf;
        if (state) {
          renderCharts(sliceAndRebase(state.chart_series || [], activeTimeframe));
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
          sortDir = key === "symbol" || key === "buy_date" ? "asc" : "desc";
        }

        document.querySelectorAll(".ledger-table th.sortable").forEach((el) => {
          el.classList.remove("active-asc", "active-desc");
          const ind = el.querySelector(".sort-ind");
          if (ind) ind.textContent = "";
        });
        th.classList.add(sortDir === "asc" ? "active-asc" : "active-desc");
        const ind = th.querySelector(".sort-ind");
        if (ind) ind.innerHTML = sortDir === "asc" ? "&uarr;" : "&darr;";

        if (state) renderLedger(state);
      });
    });
  }

  async function init() {
    setupInteractions();
    try {
      const resp = await fetch(`./data/portfolio_state.json?t=${Date.now()}`, {
        cache: "no-store",
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading portfolio_state.json`);
      state = await resp.json();
      renderHeader(state);
      renderKpis(state);
      renderCharts(sliceAndRebase(state.chart_series || [], activeTimeframe));
      renderLedger(state);
    } catch (err) {
      const banner = document.getElementById("error-banner");
      banner.hidden = false;
      banner.textContent = `ERROR LOADING PORTFOLIO DATA: ${err.message}`;
    }
  }

  init();
})();
