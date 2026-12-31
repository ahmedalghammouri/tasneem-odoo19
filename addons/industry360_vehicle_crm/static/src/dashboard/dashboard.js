/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class VehicleDashboard extends Component {
    static template = "industry360_vehicle_crm.VehicleDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.sections = [
            { key: "sales", label: _t("Sales") },
            { key: "crm", label: _t("Leads") },
            { key: "stock", label: _t("Stock") },
        ];
        this.periods = [
            { key: "month", label: _t("This month") },
            { key: "last_month", label: _t("Last month") },
            { key: "quarter", label: _t("This quarter") },
            { key: "year", label: _t("This year") },
            { key: "custom", label: _t("Custom dates") },
        ];
        this.state = useState({
            section: "sales",
            period: "month",
            companyId: 0,
            dateFrom: "",
            dateTo: "",
            data: { tiles: [], tables: [], branches: [] },
        });
        this.request = 0;
        onWillStart(() => this.load());
    }

    get filters() {
        const { section, period, companyId, dateFrom, dateTo } = this.state;
        return { section, period, companyId, dateFrom, dateTo };
    }

    async load() {
        const request = ++this.request;
        const f = this.filters;
        const data = await this.orm.call("industry360.vehicle.dashboard", "get_dashboard", [], {
            section: f.section,
            period: f.period,
            company_id: f.companyId || false,
            date_from: f.dateFrom || null,
            date_to: f.dateTo || null,
        });
        // A slower earlier answer never replaces the latest choice.
        if (request === this.request) {
            this.state.data = data;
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
