/* Infonusolutions — weekly / monthly / yearly revenue vs cost vs profit charts */
(function () {
  "use strict";

  const read = (id) => JSON.parse(document.getElementById(id).textContent);
  const datasets = {
    weekly: read("data-weekly"),
    monthly: read("data-monthly"),
    yearly: read("data-yearly"),
  };

  const COLORS = {
    revenue: "#33425B",
    cost: "#29252C",
    profit: "#F33535",
    expense: "#D42222",
    grid: "#D8E9F0",
    text: "#29252C",
  };

  const money = (value) => "₹ " + window.formatINR(value);

  const tooltipMoney = {
    callbacks: {
      label: (ctx) => ` ${ctx.dataset.label}: ${money(ctx.parsed.y)}`,
    },
  };

  // ------------------------------------------------------------------ //
  // Main finance chart (mixed bar + line)
  // ------------------------------------------------------------------ //
  const financeCtx = document.getElementById("financeChart");
  const financeChart = new Chart(financeCtx, {
    type: "bar",
    data: {
      labels: [],
      datasets: [
        {
          label: "Revenue",
          data: [],
          backgroundColor: COLORS.revenue,
          borderRadius: 4,
          order: 2,
        },
        {
          label: "Cost",
          data: [],
          backgroundColor: "rgba(41,37,44,0.45)",
          borderRadius: 4,
          order: 3,
        },
        {
          label: "Profit / Loss",
          data: [],
          type: "line",
          borderColor: COLORS.profit,
          backgroundColor: COLORS.profit,
          borderWidth: 2.5,
          tension: 0.3,
          pointRadius: 3,
          order: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: COLORS.text, font: { weight: "600" }, usePointStyle: true } },
        tooltip: tooltipMoney,
      },
      scales: {
        x: { ticks: { color: COLORS.text }, grid: { display: false } },
        y: { ticks: { color: COLORS.text, callback: (v) => "₹" + Number(v).toLocaleString("en-IN") }, grid: { color: COLORS.grid }, beginAtZero: true },
      },
    },
  });

  // ------------------------------------------------------------------ //
  // Expense trend chart
  // ------------------------------------------------------------------ //
  const expenseChart = new Chart(document.getElementById("expenseChart"), {
    type: "bar",
    data: { labels: [], datasets: [{ label: "Expenses", data: [], backgroundColor: COLORS.expense, borderRadius: 4 }] },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: tooltipMoney,
      },
      scales: {
        x: { ticks: { color: COLORS.text }, grid: { display: false } },
        y: { ticks: { color: COLORS.text, callback: (v) => "₹" + Number(v).toLocaleString("en-IN") }, grid: { color: COLORS.grid }, beginAtZero: true },
      },
    },
  });

  // ------------------------------------------------------------------ //
  // Period switching
  // ------------------------------------------------------------------ //
  function setPeriod(period) {
    const data = datasets[period] || datasets.weekly;

    financeChart.data.labels = data.labels;
    financeChart.data.datasets[0].data = data.revenue;
    financeChart.data.datasets[1].data = data.cost;
    financeChart.data.datasets[2].data = data.profit;
    financeChart.update();

    expenseChart.data.labels = data.labels;
    expenseChart.data.datasets[0].data = data.expenses;
    expenseChart.update();

    const totals = data.totals || {};
    document.getElementById("kpiRevenue").textContent = money(totals.revenue || 0);
    document.getElementById("kpiCost").textContent = money(totals.cost || 0);
    document.getElementById("kpiExpenses").textContent = money(totals.expenses || 0);

    const profit = totals.profit || 0;
    const profitEl = document.getElementById("kpiProfit");
    profitEl.textContent = money(profit);
    profitEl.className = "mt-1 text-2xl font-extrabold " + (profit >= 0 ? "text-emerald-600" : "text-brand-red");

    document.getElementById("kpiInvoices").textContent =
      (totals.invoices || 0) + " invoice" + (totals.invoices === 1 ? "" : "s") + " in this period";

    document.querySelectorAll(".period-tab").forEach((tab) => {
      const active = tab.dataset.period === period;
      tab.className =
        "period-tab rounded-md px-4 py-2 transition " +
        (active ? "bg-brand-red text-white shadow" : "text-brand-slate hover:bg-white");
    });

    try {
      localStorage.setItem("infonus_period", period);
    } catch (e) { /* private mode */ }
  }

  document.querySelectorAll(".period-tab").forEach((tab) => {
    tab.addEventListener("click", () => setPeriod(tab.dataset.period));
  });

  let initial = "weekly";
  try {
    const saved = localStorage.getItem("infonus_period");
    if (saved && datasets[saved]) initial = saved;
  } catch (e) { /* ignore */ }
  setPeriod(initial);
})();
