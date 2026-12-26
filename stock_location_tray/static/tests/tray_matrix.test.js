// Copyright 2026 Validatus
// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import {expect, test} from "@odoo/hoot";
import {LocationTrayMatrixField} from "@stock_location_tray/js/backend/stock_location_tray.esm";

for (const scenario of [
    {name: "unsaved preview", resId: false, dirty: true, expected: 0},
    {name: "dirty configuration", resId: 42, dirty: true, expected: 0},
    {name: "buffered pending changes", resId: 42, pending: true, expected: 0},
    {name: "saved clean navigation", resId: 42, expected: 1},
    {name: "readonly preview", resId: 42, readonly: true, expected: 0},
    {name: "empty matrix", resId: 42, empty: true, expected: 0},
]) {
    test(scenario.name, async () => {
        const calls = [];
        const actions = [];
        const field = Object.create(LocationTrayMatrixField.prototype);
        const record = {
            resId: scenario.resId,
            resModel: "stock.location",
            dirty: Boolean(scenario.dirty),
            data: {
                tray_matrix: scenario.empty
                    ? {}
                    : {
                          cells: [
                              [0, 0],
                              [0, 0],
                          ],
                          selected: [],
                      },
            },
            async isDirty() {
                this.dirty ||= Boolean(scenario.pending);
                return this.dirty;
            },
        };
        field.props = {
            name: "tray_matrix",
            record,
            clickAction: scenario.readonly ? undefined : "action_tray_matrix_click",
        };
        field.canvasRef = {
            el: {
                width: 100,
                height: 100,
                getBoundingClientRect: () => ({left: 0, top: 0}),
            },
        };
        field.orm = {
            async call(...args) {
                calls.push(args);
                return {res_id: 7};
            },
        };
        field.action = {
            async doAction(action) {
                actions.push(action);
            },
        };
        await field._onClick({clientX: 50, clientY: 25});
        expect(calls).toHaveLength(scenario.expected);
        expect(actions).toHaveLength(scenario.expected);
        if (scenario.expected) {
            expect(calls[0]).toEqual([
                "stock.location",
                "action_tray_matrix_click",
                [[42], 0, 1],
                {},
            ]);
        }
    });
}
