// Copyright Camptocamp SA; Odoo 20 compatibility adaptation.
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
import {Component, t, useProps} from "@odoo/owl";
import {_t} from "@web/core/l10n/translation";
import {registry} from "@web/core/registry";
import {standardFieldProps} from "@web/views/fields/standard_field_props";
import {useService} from "@web/core/utils/hooks";

export class LocationTrayMatrixField extends Component {
    static template = "stock_location_tray.LocationTrayMatrix";
    props = useProps({...standardFieldProps, clickAction: t.string().optional()});
    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
    }
    get value() {
        return this.props.record.data[this.props.name] || {};
    }
    get cells() {
        const matrix = this.value.cells || [];
        return matrix
            .flatMap((row, y) =>
                row.map((occupied, x) => ({
                    x,
                    y,
                    occupied,
                    key: `${x}-${y}`,
                    selected:
                        this.value.selected?.[0] === x &&
                        this.value.selected?.[1] === y,
                }))
            )
            .reverse()
            .sort((a, b) => b.y - a.y || a.x - b.x);
    }
    get gridStyle() {
        return `display:grid;grid-template-columns:repeat(${this.value.cells?.[0]?.length || 1}, minmax(0, 1fr));gap:3px;min-height:80px;width:100%;`;
    }
    async onCell(cell) {
        if (!this.props.clickAction || !this.props.record.resId) {
            return;
        }
        const action = await this.orm.call(
            this.props.record.resModel,
            this.props.clickAction,
            [[this.props.record.resId], cell.x, cell.y]
        );
        if (action) {
            await this.action.doAction(action);
        }
    }
}
registry.category("fields").add("location_tray_matrix", {
    component: LocationTrayMatrixField,
    supportedOptions: [
        {label: _t("Cell click action"), name: "click_action", type: "string"},
    ],
    supportedTypes: ["json"],
    extractProps({options}) {
        return {clickAction: options.click_action};
    },
});
