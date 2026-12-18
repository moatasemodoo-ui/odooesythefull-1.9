/** @odoo-module **/
// SPDX-License-Identifier: LGPL-3.0-or-later

import { GraphRenderer } from "@web/views/graph/graph_renderer";
import { patch } from "@web/core/utils/patch";
import { useBus } from "@web/core/utils/hooks";

// ---------------------------------------------------------------------------
// OdooESY chart identity — applied to EVERY Chart.js graph in the system
// (core analysis views and the custom addons' graph views alike), so all
// charts share the professional smooth-curve language of the accounting
// dashboard's journal-card sparklines:
//   line -> tension 0.4 Bezier curve, soft translucent area fill, tiny points
//   bar  -> rounded bars in the same palette (the cumulated overlay line is
//           smoothed too and drawn in brand gold)
//   pie  -> same palette; legend chips are recoloured to match the slices
//           (core builds pie legend colors from its own palette function)
// ---------------------------------------------------------------------------
const ESY_CHART_PALETTE = [
    "#16B8A6", // design-system teal (primary, spec 2026-11-28)
    "#85466F", // design-system mauve (secondary, spec 2026-11-28)
    "#398F8A", // design-system teal, light-mode shade
    "#E9A426", // brand gold
    "#0F2A43", // brand navy
    "#2FBF8F", // emerald bright
    "#56798E", // slate blue
    "#DBA617", // warm amber
    "#4A6FA5", // steel blue
    "#C08A3E", // bronze
];
const ESY_OVERLAY_COLOR = "#E9A426";

function esyAlpha(hex, alpha) {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}

function styleEsyChart(config) {
    const data = config.data;
    if (!data || !Array.isArray(data.datasets)) return;
    if (config.type === "pie") {
        // Keep core's grey for the synthetic "No data" slice untouched.
        const noDataColors = ["#d3d3d3", "#3c3e4b"];
        for (const dataset of data.datasets) {
            if (Array.isArray(dataset.backgroundColor)) {
                const colors = dataset.backgroundColor.map((current, index) =>
                    noDataColors.includes(String(current).toLowerCase())
                        ? current
                        : ESY_CHART_PALETTE[index % ESY_CHART_PALETTE.length]
                );
                dataset.backgroundColor = colors;
                dataset.hoverBackgroundColor = colors;
            }
        }
        return;
    }
    data.datasets.forEach((dataset, index) => {
        const color = ESY_CHART_PALETTE[index % ESY_CHART_PALETTE.length];
        if (dataset.type === "line" || config.type === "line") {
            // Smooth professional curve + soft area fill. Dataset-level
            // properties win over core's elements.line defaults
            // (tension: 0 / fill: stacked-only) in Chart.js resolution.
            dataset.cubicInterpolationMode = "default";
            dataset.tension = 0.4;
            dataset.borderWidth = 2;
            dataset.pointRadius = config.type === "line" ? 2 : 3;
            dataset.pointHoverRadius = 5;
            if (config.type === "line") {
                dataset.borderColor = color;
                dataset.backgroundColor = esyAlpha(color, 0.16);
                dataset.fill = true;
                dataset.pointBackgroundColor = color;
                dataset.hoverBackgroundColor = color;
            } else {
                // Cumulated line overlaid on a bar chart: keep it a pure
                // line (no fill) in brand gold so it reads as a trend.
                dataset.borderColor = ESY_OVERLAY_COLOR;
                dataset.backgroundColor = ESY_OVERLAY_COLOR;
                dataset.pointBackgroundColor = ESY_OVERLAY_COLOR;
                dataset.fill = false;
            }
        } else {
            dataset.backgroundColor = color;
            dataset.hoverBackgroundColor = esyAlpha(color, 0.85);
            dataset.borderRadius = 6;
        }
    });
}

function matchPieLegendToSlices(config) {
    if (config.type !== "pie") return;
    const labels = config.options && config.options.plugins &&
        config.options.plugins.legend && config.options.plugins.legend.labels;
    if (!labels || typeof labels.generateLabels !== "function") return;
    const generateLabels = labels.generateLabels;
    labels.generateLabels = (...args) =>
        generateLabels(...args).map((label) => {
            const chart = args[0];
            const colors = chart && chart.data && chart.data.datasets[0] &&
                chart.data.datasets[0].backgroundColor;
            if (Array.isArray(colors) && colors[label.index]) {
                return { ...label, fillStyle: colors[label.index] };
            }
            return label;
        });
}

// Canvas text cannot inherit CSS. Odoo's default graph colors are captured from
// its global cookie at module load; Min preferences belong to this user/database.
patch(GraphRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        useBus(this.env.bus, "MIN:APPEARANCE_CHANGED", () => {
            if (this.chart) this.renderChart();
        });
    },

    getChartConfig() {
        const config = super.getChartConfig(...arguments);
        styleEsyChart(config);
        matchPieLegendToSlices(config);
        if (!document.body.classList.contains("o_min_theme")) return config;
        const style = getComputedStyle(document.body);
        const ink = style.getPropertyValue("--min-ink").trim();
        const line = style.getPropertyValue("--min-line").trim();
        for (const [axis, scale] of Object.entries(config.options.scales || {})) {
            if (scale.ticks) scale.ticks.color = ink;
            if (scale.title) scale.title.color = ink;
            if (axis === "y" && scale.grid) scale.grid.color = line;
        }
        const labels = config.options.plugins.legend.labels;
        const generateLabels = labels.generateLabels;
        labels.color = ink;
        labels.generateLabels = (...args) => generateLabels(...args).map((label) => ({ ...label, fontColor: ink }));
        // Replace the line chart's cookie-colored overlay with a palette-aware grid.
        config.plugins = (config.plugins || []).map((plugin) => plugin.id !== "gridOnTop" ? plugin : {
            id: "minGridOnTop",
            afterDraw(chart) {
                const { ctx, chartArea, scales } = chart;
                ctx.save();
                ctx.strokeStyle = line;
                ctx.lineWidth = 1;
                scales.y.ticks.forEach((_, index) => {
                    const y = scales.y.getPixelForTick(index);
                    ctx.beginPath();
                    ctx.moveTo(chartArea.left - 8, y);
                    ctx.lineTo(chartArea.right, y);
                    ctx.stroke();
                });
                scales.x.ticks.forEach((_, index) => {
                    const x = scales.x.getPixelForTick(index);
                    ctx.beginPath();
                    ctx.moveTo(x, chartArea.bottom);
                    ctx.lineTo(x, chartArea.bottom + 8);
                    ctx.stroke();
                });
                for (const point of chart.getActiveElements()) {
                    const x = scales.x.getPixelForTick(point.index);
                    ctx.beginPath();
                    ctx.moveTo(x, chartArea.top);
                    ctx.lineTo(x, chartArea.bottom);
                    ctx.stroke();
                }
                ctx.restore();
            },
        });
        return config;
    },
});
