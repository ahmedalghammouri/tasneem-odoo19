/** @odoo-module **/
import { Component, onWillStart, useEffect, useRef } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { localization } from "@web/core/l10n/localization";

/** Colours come from the stylesheet, so the light and the dark theme each have their own checked set. */
function readColors(el) {
    const style = getComputedStyle(el);
    const get = (name) => style.getPropertyValue(name).trim();
    return {
        series: [1, 2, 3, 4, 5, 6].map((i) => get(`--i360-c${i}`)),
        ink: get("--i360-ink"),
        muted: get("--i360-muted"),
        grid: get("--i360-grid"),
        surface: get("--i360-surface"),
        target: get("--i360-target"),
    };
}

function compact(value) {
    const size = Math.abs(value);
    const lang = localization.code.startsWith("ar") ? "ar-u-nu-latn" : "en";
    return size >= 10000
        ? new Intl.NumberFormat(lang, { notation: "compact", maximumFractionDigits: 1 }).format(value)
        : new Intl.NumberFormat("en").format(value);
}

function full(value, unit) {
    const text = new Intl.NumberFormat("en", { maximumFractionDigits: 0 }).format(value);
    return unit ? `${text} ${unit}` : text;
}

/** Monthly columns, with an optional target line on the same axis. */
export class DashboardColumns extends Component {
    static template = "industry360_vehicle_crm.DashboardCanvas";
    static props = { chart: Object, onSelect: Function };

    setup() {
        this.canvas = useRef("canvas");
        onWillStart(() => loadBundle("web.chartjs_lib"));
        useEffect(
            (chart) => {
                const instance = this.draw(chart);
                return () => instance.destroy();
            },
            () => [this.props.chart]
        );
    }

    get label() {
        const { title, labels, series, unit } = this.props.chart;
        return `${title}. ` + series
            .map((s) => `${s.label}: ` + s.values.map((v, i) => `${labels[i]} ${full(v, unit)}`).join("، "))
            .join(". ");
    }

    draw(chart) {
        const el = this.canvas.el;
        const c = readColors(el);
        const rtl = localization.direction === "rtl";
        const font = { family: getComputedStyle(el).fontFamily, size: 12 };
        const roles = { main: c.series[0], second: c.series[1], third: c.series[2] };
        const datasets = chart.series.map((s) =>
            s.role === "target"
                ? {
                      type: "line", label: s.label, data: s.values, borderColor: c.target, backgroundColor: c.target,
                      borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, stepped: "middle", order: 0,
                  }
                : {
                      type: "bar", label: s.label, data: s.values, backgroundColor: roles[s.role],
                      hoverBackgroundColor: roles[s.role], borderRadius: 4, maxBarThickness: 26,
                      categoryPercentage: 0.7, barPercentage: 0.92, order: 1,
                  }
        );
        return new window.Chart(el, {
            data: { labels: chart.short, datasets },
            options: {
                maintainAspectRatio: false,
                animation: { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 350 },
                interaction: { mode: "index", intersect: false },
                onClick: (_ev, items) => items.length && this.props.onSelect(items[0].index),
                onHover: (ev, items) => (ev.native.target.style.cursor = items.length ? "pointer" : "default"),
                scales: {
                    x: { grid: { display: false }, border: { color: c.grid }, ticks: { color: c.muted, font, maxRotation: 0 } },
                    y: {
                        beginAtZero: true, position: rtl ? "right" : "left", border: { display: false },
                        grid: { color: c.grid }, ticks: { color: c.muted, font, maxTicksLimit: 5, precision: 0, callback: compact },
                    },
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        rtl, textDirection: rtl ? "rtl" : "ltr", titleFont: font, bodyFont: font, padding: 10,
                        callbacks: {
                            title: (items) => chart.labels[items[0].dataIndex],
                            label: (item) => ` ${item.dataset.label}: ${full(item.raw, chart.unit)}`,
                        },
                    },
                },
            },
        });
    }
}

/** Parts of one whole; the values are written in the legend beside it. */
export class DashboardShare extends Component {
    static template = "industry360_vehicle_crm.DashboardCanvas";
    static props = { table: Object, onSelect: Function };

    setup() {
        this.canvas = useRef("canvas");
        onWillStart(() => loadBundle("web.chartjs_lib"));
        useEffect(
            (table) => {
                const instance = this.draw(table);
                return () => instance.destroy();
            },
            () => [this.props.table]
        );
    }

    get label() {
        return `${this.props.table.title}: ` + this.props.table.rows.map((r) => `${r.label} ${r.measure}`).join("، ");
    }

    draw(table) {
        const el = this.canvas.el;
        const c = readColors(el);
        const rtl = localization.direction === "rtl";
        return new window.Chart(el, {
            type: "doughnut",
            data: {
                labels: table.rows.map((r) => r.label),
                datasets: [{
                    data: table.rows.map((r) => r.measure),
                    backgroundColor: table.rows.map((r) => c.series[r.color] || c.muted),
                    borderColor: c.surface, borderWidth: 2, hoverOffset: 4,
                }],
            },
            options: {
                maintainAspectRatio: false, cutout: "72%", layout: { padding: 4 },
                animation: { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 350 },
                onClick: (_ev, items) => items.length && this.props.onSelect(items[0].index),
                onHover: (ev, items) => (ev.native.target.style.cursor = items.length ? "pointer" : "default"),
                plugins: {
                    legend: { display: false },
                    tooltip: { rtl, textDirection: rtl ? "rtl" : "ltr", padding: 10 },
                },
            },
        });
    }
}
