// Copyright Camptocamp SA; Odoo 20 compatibility adaptation.
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
import {useBus, useService} from "@web/core/utils/hooks";
import {FormController} from "@web/views/form/form_controller";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {onWillUnmount} from "@odoo/owl";
import {patch} from "@web/core/utils/patch";
import {registry} from "@web/core/registry";

// Only show shuttle-scoped notifications on the matching shuttle page.
registry.category("web_notify_filters").add("stock_vertical_lift", (payload) => {
    const info = payload.params?.shuttle_info;
    if (!info) {
        return true;
    }
    const parts = globalThis.location.pathname.split("/");
    return Object.entries(info).some(
        ([model, id]) =>
            id && parts.some((part, i) => part === model && Number(parts[i + 1]) === id)
    );
});

const models = new Set([
    "vertical.lift.operation.pick",
    "vertical.lift.operation.put",
    "vertical.lift.operation.inventory",
]);
const switches = new Map([
    ["OBTswitch-pick", "switch_pick"],
    ["OBTswitch-put", "switch_put"],
    ["OBTswitch-inventory", "switch_inventory"],
]);

patch(KanbanController.prototype, {
    async openRecord(record, options) {
        if (
            record.resModel === "vertical.lift.shuttle" &&
            (this.props.className || "").includes("open_shuttle_screen")
        ) {
            const action = await this.env.services.orm.call(
                record.resModel,
                "action_open_screen",
                [[record.resId]]
            );
            return this.actionService.doAction(action);
        }
        return super.openRecord(record, options);
    },
});

patch(FormController.prototype, {
    setup() {
        super.setup();
        if (!models.has(this.props.resModel)) {
            return;
        }
        const barcode = useService("barcode");
        const bus = useService("bus_service");
        const channel = "notify_vertical_lift_screen";
        let busy = false;
        const refresh = (payload) => {
            const root = this.model.root;
            if (
                !busy &&
                payload.action === "refresh" &&
                root &&
                payload.params?.id === root.resId &&
                payload.params?.model === root.resModel &&
                !document.querySelector(".o_dialog:not(.o_inactive_modal)")
            ) {
                this.model.load();
            }
        };
        bus.addChannel(channel);
        bus.subscribe("notification", refresh);
        onWillUnmount(() => {
            bus.unsubscribe("notification", refresh);
            bus.deleteChannel(channel);
        });
        useBus(barcode.bus, "barcode_scanned", async (ev) => {
            const root = this.model.root;
            const code = ev.detail.barcode;
            if (
                !root?.resId ||
                busy ||
                this.env.inDialog ||
                document.querySelector(".o_dialog:not(.o_inactive_modal)")
            ) {
                return;
            }
            const method = switches.get(code);
            // Standard Odoo handlers click visible barcode_trigger buttons.
            if (!method && /^(OBT|OCD)/.test(code)) {
                return;
            }
            busy = true;
            try {
                if ((await root.isDirty()) && !(await root.save())) {
                    return;
                }
                const action = await this.orm.call(
                    root.resModel,
                    method || "action_scan_barcode",
                    method ? [[root.resId]] : [[root.resId], code]
                );
                if (action) {
                    await this.actionService.doAction(action);
                } else {
                    await this.model.load();
                }
            } finally {
                busy = false;
            }
        });
    },
});
