// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
import "@stock_location_tray/js/backend/stock_location_tray.esm";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import {expect, test} from "@odoo/hoot";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {registry} from "@web/core/registry";

class Tray extends models.Model {
    _name = "stock.location.tray.test";
    tray_matrix = fields.Json();
    _records = [
        {
            id: 1,
            tray_matrix: {
                cells: [
                    [1, 0],
                    [0, 1],
                ],
                selected: [1, 0],
            },
        },
        {id: 2, tray_matrix: false},
    ];
}

defineModels([Tray]);
defineMailModels();

const matrix = '.o_field_widget[name="tray_matrix"]';

test("tray matrix has valid Odoo 20 field registry metadata", () => {
    const widget = registry.category("fields").get("location_tray_matrix");
    expect(widget.supportedTypes).toEqual(["json"]);
    expect(Boolean(widget.supportedOptions[0].label)).toBe(true);
    expect(
        widget.extractProps({options: {click_action: "action_tray_matrix_click"}})
    ).toEqual({clickAction: "action_tray_matrix_click"});
});

test("empty JSON value renders without cells", async () => {
    await mountView({
        type: "form",
        resModel: "stock.location.tray.test",
        resId: 2,
        arch: '<form><field name="tray_matrix" widget="location_tray_matrix"/></form>',
    });
    expect(`${matrix} button`).toHaveCount(0);
});

test("tray matrix renders cells without a click action", async () => {
    await mountView({
        type: "form",
        resModel: "stock.location.tray.test",
        resId: 1,
        arch: '<form><field name="tray_matrix" widget="location_tray_matrix"/></form>',
    });
    expect(`${matrix} button`).toHaveCount(4);
    expect(`${matrix} button:disabled`).toHaveCount(4);
    expect(`${matrix} button[title="X2 Y1"]`).toHaveCount(1);
});

test("clicking a cell calls the configured method with zero-based coordinates", async () => {
    onRpc("action_tray_matrix_click", ({model, args}) => {
        expect(model).toBe("stock.location.tray.test");
        expect(args).toEqual([[1], 1, 0]);
        expect.step("cell clicked");
        return false;
    });
    await mountView({
        type: "form",
        resModel: "stock.location.tray.test",
        resId: 1,
        arch: `<form><field name="tray_matrix" widget="location_tray_matrix"
        options="{'click_action': 'action_tray_matrix_click'}"/></form>`,
    });
    expect(`${matrix} button:enabled`).toHaveCount(4);
    await contains(`${matrix} button[title="X2 Y1"]`).click();
    await expect.waitForSteps(["cell clicked"]);
});
