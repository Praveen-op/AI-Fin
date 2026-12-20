/**
 * Canvas chart renderers for FinTrack AI Dashboard (Cashflow Bar Chart & Category Donut).
 */

const CHART_PALETTE = [
  "#3b82f6",
  "#10b981",
  "#f59e0b",
  "#ec4899",
  "#8b5cf6",
  "#06b6d4",
  "#f97316",
  "#84cc16",
];

const CURRENCY_CONFIG = {
  INR: { symbol: "₹", locale: "en-IN", code: "INR" },
  USD: { symbol: "$", locale: "en-US", code: "USD" },
  EUR: { symbol: "€", locale: "en-IE", code: "EUR" },
};

function getCurrencyMeta(currencyCode) {
  return CURRENCY_CONFIG[currencyCode] || CURRENCY_CONFIG.USD;
}

function formatMoney(val, currencyCode = "USD") {
  const num = Number(val || 0);
  const meta = getCurrencyMeta(currencyCode);
  const absFormatted = Math.abs(num).toLocaleString(meta.locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${num < 0 ? "-" : ""}${meta.symbol}${absFormatted}`;
}

function formatMoneyShort(val, currencyCode = "USD") {
  const num = Number(val || 0);
  const meta = getCurrencyMeta(currencyCode);
  if (Math.abs(num) >= 1000) {
    return meta.symbol + (num / 1000).toFixed(1) + "k";
  }
  return meta.symbol + Math.round(num);
}

function renderCashflowChart(canvas, series, currencyCode = "USD") {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (!series || series.length === 0) {
    ctx.fillStyle = "#94a3b8";
    ctx.font = "14px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No cashflow data yet", w / 2, h / 2);
    return;
  }

  const pad = { top: 26, right: 20, bottom: 40, left: 56 };
  const plotW = w - pad.left - pad.right;
  const plotH = h - pad.top - pad.bottom;

  const maxVal = Math.max(
    100,
    ...series.flatMap((d) => [Number(d.income || 0), Number(d.expense || 0)])
  );

  // Gridlines
  ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px Inter, sans-serif";
  ctx.textAlign = "right";

  const steps = 4;
  for (let i = 0; i <= steps; i++) {
    const ratio = i / steps;
    const y = pad.top + plotH - ratio * plotH;
    ctx.save();
    ctx.setLineDash(i === 0 ? [] : [4, 4]);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(w - pad.right, y);
    ctx.stroke();
    ctx.restore();
    ctx.fillText(formatMoneyShort(maxVal * ratio, currencyCode), pad.left - 8, y + 4);
  }

  // Grouped bars
  const groupW = plotW / series.length;
  const barW = Math.min(22, Math.max(8, groupW * 0.28));
  const gap = 5;

  function drawRoundedTopBar(x, y, bw, bh, color) {
    if (bh <= 0) return;
    const r = Math.min(5, bw / 2, bh);
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(x, y + bh);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.lineTo(x + bw - r, y);
    ctx.quadraticCurveTo(x + bw, y, x + bw, y + r);
    ctx.lineTo(x + bw, y + bh);
    ctx.closePath();
    ctx.fill();
  }

  series.forEach((d, idx) => {
    const cx = pad.left + idx * groupW + groupW / 2;
    const incH = (Number(d.income || 0) / maxVal) * plotH;
    const expH = (Number(d.expense || 0) / maxVal) * plotH;

    drawRoundedTopBar(cx - barW - gap / 2, pad.top + plotH - incH, barW, incH, "#10b981");
    drawRoundedTopBar(cx + gap / 2, pad.top + plotH - expH, barW, expH, "#ef4444");

    // Month label
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(d.month, cx, h - 14);
  });

  // Legend
  ctx.textAlign = "left";
  ctx.font = "12px sans-serif";
  ctx.fillStyle = "#10b981";
  ctx.fillRect(pad.left, 8, 10, 10);
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText("Income", pad.left + 14, 17);

  ctx.fillStyle = "#ef4444";
  ctx.fillRect(pad.left + 74, 8, 10, 10);
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText("Expense", pad.left + 88, 17);
}

function renderCategoryDonut(canvas, legendEl, breakdown, currencyCode = "USD") {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (legendEl) legendEl.innerHTML = "";

  const total = (breakdown || []).reduce((acc, item) => acc + Number(item.total || 0), 0);
  if (!breakdown || breakdown.length === 0 || total <= 0) {
    ctx.strokeStyle = "#283548";
    ctx.lineWidth = 24;
    ctx.beginPath();
    ctx.arc(w / 2, h / 2, Math.min(w, h) / 2 - 24, 0, Math.PI * 2);
    ctx.stroke();

    ctx.fillStyle = "#94a3b8";
    ctx.font = "13px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No expenses", w / 2, h / 2 + 4);
    if (legendEl) {
      legendEl.innerHTML = `<div class="muted">Add expenses in this month to view category distribution.</div>`;
    }
    return;
  }

  const cx = w / 2;
  const cy = h / 2;
  const radius = Math.min(w, h) / 2 - 18;
  const innerRadius = radius * 0.6;
  let startAngle = -Math.PI / 2;

  breakdown.forEach((item, idx) => {
    const color = CHART_PALETTE[idx % CHART_PALETTE.length];
    const sliceAngle = (Number(item.total) / total) * Math.PI * 2;
    const endAngle = startAngle + sliceAngle;

    ctx.beginPath();
    ctx.arc(cx, cy, radius, startAngle, endAngle);
    ctx.arc(cx, cy, innerRadius, endAngle, startAngle, true);
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 2;
    ctx.stroke();

    startAngle = endAngle;

    if (legendEl) {
      const row = document.createElement("div");
      row.className = "legend-item";
      row.innerHTML = `
        <span><span class="legend-dot" style="background:${color}"></span>${escapeHtml(item.category)}</span>
        <span>${formatMoney(item.total, currencyCode)} (${item.percentage}%)</span>
      `;
      legendEl.appendChild(row);
    }
  });

  // Center text
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("Total Spend", cx, cy - 6);
  ctx.fillStyle = "#f1f5f9";
  ctx.font = "bold 16px sans-serif";
  ctx.fillText(formatMoney(total, currencyCode), cx, cy + 14);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
