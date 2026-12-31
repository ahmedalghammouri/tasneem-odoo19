/** @odoo-module **/
import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { DashboardColumns, DashboardShare } from "./dashboard_chart";

const ICONS = {
    overview: "fa-home",
    management: "fa-briefcase",
    sales: "fa-shopping-cart",
    crm: "fa-users",
    stock: "fa-car",
    dms: "fa-wrench",
    finance: "fa-balance-scale",
    hr: "fa-id-card-o",
};
const SHOWN_ROWS = 6;

export class VehicleDashboard extends Component {
    static template = "industry360_vehicle_crm.VehicleDashboard";
    static components = { DashboardColumns, DashboardShare };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.root = useRef("root");
        this.icons = ICONS;
        this.periods = [
            { key: "month", label: _t("This month") },
            { key: "last_month", label: _t("Last month") },
            { key: "quarter", label: _t("This quarter") },
            { key: "year", label: _t("This year") },
            { key: "custom", label: _t("Custom dates") },
        ];
        // Back from a list of records: the same section, period and branch.
        const kept = this.props.state?.i360Filters || {};
        this.state = useState({
            section: "",
            period: "month",
            companyId: 0,
            dateFrom: "",
            dateTo: "",
            ...kept,
            loading: false,
            failed: false,
            asTable: {},
            data: { sections: [], tiles: [], tables: [], charts: [], branches: [] },
        });
        useSetupAction({ rootRef: this.root, getLocalState: () => ({ i360Filters: this.filters }) });
        this.request = 0;
        onWillStart(() => this.load());
    }

    get filters() {
        const { section, period, companyId, dateFrom, dateTo } = this.state;
        return { section, period, companyId, dateFrom, dateTo };
    }

    tiles(kind) {
        const tiles = this.state.data.tiles.filter((tile) => tile.kind === kind);
        // What needs someone comes before what is clear.
        return kind === "todo" ? tiles.sort((a, b) => b.alert - a.alert) : tiles;
    }

    get wide() {
        return this.state.data.tables.filter((table) => table.rows.length && table.view === "table" && table.columns.length > 4);
    }

    get cards() {
        return this.state.data.tables.filter((table) => table.rows.length && !this.wide.includes(table));
    }

    /** A chart whose months are all zero says nothing: it is named with the empty tables instead. */
    get charts() {
        return this.state.data.charts.filter((chart) => this.hasFigures(chart));
    }

    hasFigures(chart) {
        return chart.series.some((serie) => serie.role !== "target" && serie.values.some((value) => value));
    }

    get emptyTitles() {
        const empty = this.state.data.charts.filter((chart) => !this.hasFigures(chart));
        return [...empty, ...this.state.data.tables.filter((table) => !table.rows.length)]
            .map((item) => item.title).join(" · ");
    }

    showsTable(table) {
        return this.state.asTable[table.key] ?? table.view === "table";
    }

    toggle(table) {
        this.state.asTable[table.key] = !this.showsTable(table);
    }

    rows(table) {
        return table.view === "bars" ? table.rows.slice(0, SHOWN_ROWS) : table.rows;
    }

    main(table, row) {
        return row.values.at(table.main);
    }

    total(table) {
        return table.rows.reduce((sum, row) => sum + row.measure, 0);
    }

    changeText(change) {
        if (change.pct === null) {
            return change.same ? _t("No change") : _t("New");
        }
        return change.same ? _t("No change") : `${change.up ? "▲" : "▼"} ${Math.abs(change.pct)}%`;
    }

    async load() {
        const request = ++this.request;
        const f = this.filters;
        this.state.loading = true;
        try {
            const data = await this.orm.call("industry360.vehicle.dashboard", "get_dashboard", [], {
                section: f.section || null,
                period: f.period,
                company_id: f.companyId || false,
                date_from: f.dateFrom || null,
                date_to: f.dateTo || null,
            });
            // A slower earlier answer never replaces the latest choice.
            if (request === this.request) {
                this.state.data = data;
                this.state.section = data.section;
                this.state.failed = false;
            }
        } catch (error) {
            if (request === this.request) {
                this.state.failed = true;
            }
            throw error;
        } finally {
            if (request === this.request) {
                this.state.loading = false;
            }
        }
    }

    setSection(section) {
        this.state.section = section;
        return this.load();
    }

    setPeriod(ev) {
        this.state.period = ev.target.value;
        if (this.state.period === "custom") {
            // Start from the dates on the screen, so there is always a valid range.
            this.state.dateFrom = this.state.data.date_from;
            this.state.dateTo = this.state.data.date_to;
        }
        return this.load();
    }

    setBranch(ev) {
        this.state.companyId = parseInt(ev.target.value) || 0;
        return this.load();
    }

    setDate(field, ev) {
        this.state[field] = ev.target.value;
        const { dateFrom, dateTo } = this.state;
        if (dateFrom && dateTo && dateFrom <= dateTo) {
            return this.load();
        }
    }

    openMonth(chart, index) {
        this.open(`${chart.title}: ${chart.labels[index]}`, chart.model, chart.domains[index]);
    }

    openRow(table, row) {
        this.open(`${table.title}: ${row.label}`, table.model, row.domain);
    }

    open(label, model, domain) {
        if (!model) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: label,
            res_model: model,
            domain,
            views: model === "industry360.vin.margin.report" ? [[false, "list"]] : [[false, "list"], [false, "form"]],
        });
    }
}

registry.category("actions").add("industry360_vehicle_dashboard", VehicleDashboard);
