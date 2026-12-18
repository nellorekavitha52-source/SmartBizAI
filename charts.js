/* Chart.js charts. Amounts arrive in minor units (paise / cents). */
(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("chart-data").textContent);
  const { symbol } = JSON.parse(document.getElementById("chart-config").textContent);
  const colors = ["#6366f1", "#10b981", "#f59e0b", "#ec4899", "#06b6d4", "#8b5cf6", "#ef4444", "#84cc16"];
  const series = data.series || [];
  const specs = {
    revenue: { type: "line", labels: series.map((d) => d.label), values: series.map((d) => d.revenue / 100), money: true, name: "Revenue" },
    sales: { type: "bar", labels: series.map((d) => d.label), values: series.map((d) => d.sales), name: "Sales" },
    top: { type: "bar", horizontal: true, labels: (data.top || []).map((d) => d.name), values: (data.top || []).map((d) => d.units), name: "Units sold" },
    categories: { type: "doughnut", labels: (data.categories || []).map((d) => d.name), values: (data.categories || []).map((d) => d.revenue / 100), money: true, name: "Sales" },
    payments: { type: "doughnut", labels: (data.payments || []).map((d) => d.name), values: (data.payments || []).map((d) => d.revenue / 100), money: true, name: "Revenue" },
  };
  const format = (v, money) => (money ? symbol : "") + Number(v).toLocaleString();
  let charts = [];

  function message(canvas, text) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = text;
    canvas.replaceWith(p);
  }

  /* If the Chart.js CDN is unreachable (offline), show the numbers as a list. */
  function fallback(canvas, spec) {
    const box = document.createElement("div");
    box.className = "chart-fallback";
    const note = document.createElement("p");
    note.className = "muted";
    note.textContent = "Charts need an internet connection to load Chart.js. Showing values instead.";
    box.append(note);
    spec.labels.forEach((label, i) => {
      const row = document.createElement("div");
      row.className = "row-item";
      row.append(Object.assign(document.createElement("span"), { textContent: label }),
        Object.assign(document.createElement("strong"), { textContent: format(spec.values[i], spec.money) }));
      box.append(row);
    });
    canvas.replaceWith(box);
  }

  function draw() {
    charts.forEach((c) => c.destroy());
    charts = [];
    const style = getComputedStyle(document.documentElement);
    Chart.defaults.color = style.getPropertyValue("--muted").trim();
    Chart.defaults.borderColor = style.getPropertyValue("--line").trim();
    document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
      const spec = specs[canvas.dataset.chart];
      const round = spec.type === "doughnut";
      const valueAxis = spec.horizontal ? "x" : "y";
      charts.push(new Chart(canvas, {
        type: spec.type,
        data: { labels: spec.labels, datasets: [{
          label: spec.name, data: spec.values,
          backgroundColor: spec.type === "line" ? "#6366f126" : round ? colors : "#6366f1",
          borderColor: spec.type === "line" ? "#6366f1" : "transparent",
          borderWidth: 2, fill: true, tension: 0.35, borderRadius: 6, pointRadius: spec.values.length > 40 ? 0 : 3,
        }] },
        options: {
          responsive: true, maintainAspectRatio: false, indexAxis: spec.horizontal ? "y" : "x",
          interaction: { mode: round ? "nearest" : "index", intersect: round },
          plugins: {
            legend: { display: round, position: "bottom" },
            tooltip: { callbacks: { label: (c) => `${round ? c.label : spec.name}: ${format(c.raw, spec.money)}` } },
          },
          scales: round ? {} : { [valueAxis]: { beginAtZero: true, ticks: { precision: 0, callback: (v) => format(v, spec.money) } } },
        },
      }));
    });
  }

  document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
    const spec = specs[canvas.dataset.chart];
    if (!spec.values.some((v) => v > 0)) message(canvas, "No sales data for this period yet.");
    else if (!window.Chart) fallback(canvas, spec);
  });
  if (window.Chart) { draw(); document.addEventListener("themechange", draw); }
})();
