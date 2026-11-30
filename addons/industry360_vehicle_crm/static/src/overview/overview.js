/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class VehicleOverview extends Component {
    static template = "industry360_vehicle_crm.VehicleOverview";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: { tiles: [] } });
        onWillStart(async () => {
            await this.load();
        });
    }

    async load() {
        this.state.data = await this.orm.call("industry360.vehicle.overview", "get_overview", []);
    }

    open(label, model, domain) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: label,
            res_model: model,
            domain,
            views: [
                [false, "list"],
                [false, "form"],
            ],
        });
    }
}

registry.category("actions").add("industry360_vehicle_overview", VehicleOverview);
