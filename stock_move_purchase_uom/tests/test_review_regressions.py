# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from decimal import Decimal

from odoo import Command
from odoo.tests import Form

from .test_common import TestCommon
from .test_scenarios import TestPurchaseUnitScenarios


class TestReviewRegressions(TestCommon):
    _receipt = TestPurchaseUnitScenarios._receipt
    _move_values = TestPurchaseUnitScenarios._move_values

    def test_completed_receipt_extra_line(self):
        receipt = self._receipt()
        original = receipt.move_ids
        original_unit = original.product_uom
        original_quantity = original.quantity
        self.env["stock.move.line"].create(
            {
                "picking_id": receipt.id,
                "product_id": self.product.id,
                "product_uom_id": self.cm_uom.id,
                "quantity": 100,
                "location_id": receipt.location_id.id,
                "location_dest_id": receipt.location_dest_id.id,
            }
        )
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, receipt.location_dest_id
            ),
            300,
        )
        self.assertEqual(original.product_uom, original_unit)
        self.assertEqual(original.quantity, original_quantity)

    def test_two_disabled_types_preserve_manual_unit(self):
        self.product.uom_ids = [Command.link(self.meter_uom.id)]
        self.stock_picking_type_2.use_purchase_uom = False
        picking = Form(self.env["stock.picking"])
        picking.partner_id = self.partner
        picking.picking_type_id = self.stock_picking_type
        picking.location_id = self.location
        picking.location_dest_id = self.location_dest
        with picking.move_ids.new() as line:
            line.product_id = self.product
            line.product_uom = self.meter_uom
            line.product_uom_qty = 2
        picking.picking_type_id = self.stock_picking_type_2
        with picking.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, self.meter_uom)
            self.assertEqual(line.product_uom_qty, 2)
        saved = picking.save()
        reopened = Form(saved)
        reopened.partner_id = self.env["res.partner"].create(
            {"name": "Another unit partner"}
        )
        with reopened.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, self.meter_uom)
            self.assertEqual(line.product_uom_qty, 2)
        reopened.picking_type_id = self.stock_picking_type
        with reopened.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, self.meter_uom)
            self.assertEqual(line.product_uom_qty, 2)
        reopened.picking_type_id = self.env["stock.picking.type"]
        reopened.picking_type_id = self.stock_picking_type_2
        with reopened.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, self.meter_uom)
            self.assertEqual(line.product_uom_qty, 2)
        reopened.save()

    def test_missing_setting_keeps_manual_unit_on_type_change(self):
        self.product.stock_purchase_uom_id = False
        self.product.uom_ids = [Command.link(self.meter_uom.id)]
        picking = Form(self.env["stock.picking"])
        picking.partner_id = self.partner
        picking.picking_type_id = self.stock_picking_type
        picking.location_id = self.location
        picking.location_dest_id = self.location_dest
        with picking.move_ids.new() as line:
            line.product_id = self.product
            line.product_uom = self.meter_uom
            line.product_uom_qty = 2
        picking.picking_type_id = self.stock_picking_type_2
        with picking.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, self.meter_uom)
            self.assertEqual(line.product_uom_qty, 2)

    def test_context_default_unit_preserved_when_disabled(self):
        values = self._move_values(
            picking_type_id=self.stock_picking_type.id, product_uom_qty=2
        )
        values.pop("product_uom")
        move = (
            self.env["stock.move"]
            .with_context(default_product_uom=self.meter_uom.id)
            .create(values)
        )
        self.assertEqual(move.product_uom, self.meter_uom)
        self.assertEqual(move.product_uom_qty, 2)

    def test_empty_rounding_method_has_closest_fallback(self):
        self.stock_picking_type_2.purchase_uom_rounding_method = False
        move = self.env["stock.move"].create(self._move_values())
        self.assertEqual(move.product_uom, self.meter_uom)
        self.assertEqual(move.product_uom_qty, 1)

    def test_backorder_keeps_unit_after_product_configuration_change(self):
        supplier = self.env.ref("stock.stock_location_suppliers")
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.stock_picking_type_2.id,
                "location_id": supplier.id,
                "location_dest_id": self.location.id,
                "move_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom": self.meter_uom.id,
                            "product_uom_qty": 2,
                            "location_id": supplier.id,
                            "location_dest_id": self.location.id,
                        }
                    )
                ],
            }
        )
        picking.action_confirm()
        self.product.stock_purchase_uom_id = self.env["uom.uom"].create(
            {
                "name": "Pack of three meters",
                "relative_factor": 3,
                "relative_uom_id": self.meter_uom.id,
            }
        )
        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        picking._action_done()
        backorder = self.env["stock.picking"].search(
            [("backorder_id", "=", picking.id)]
        )
        self.assertEqual(len(backorder), 1)
        self.assertEqual(backorder.move_ids.product_uom, self.meter_uom)
        self.assertEqual(backorder.move_ids.product_uom_qty, 1)
        self.assertEqual(backorder.move_ids.product_qty, 100)

    def test_context_default_product_gets_correct_source_unit(self):
        values = self._move_values()
        values.pop("product_id")
        values.pop("product_uom")
        move = (
            self.env["stock.move"]
            .with_context(default_product_id=self.product.id)
            .create(values)
        )
        self.assertEqual(move.product_uom, self.meter_uom)
        self.assertEqual(move.product_uom_qty, 1)

    def test_native_numeric_input_types(self):
        for quantity in ("100.0", Decimal("100.0"), False, ""):
            with self.subTest(quantity=repr(quantity)):
                move = self.env["stock.move"].create(
                    self._move_values(product_uom_qty=quantity)
                )
                self.assertEqual(move.product_uom, self.meter_uom)
                self.assertEqual(move.product_uom_qty, 1 if quantity else 0)

    def test_reception_report_split_preserves_physical_demand(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.stock_picking_type_2.id,
                "location_id": self.location.id,
                "location_dest_id": self.location_dest.id,
                "move_ids": [Command.create(self._move_values(product_uom_qty=200))],
            }
        )
        picking.action_confirm()
        out = picking.move_ids
        incoming = self.env["stock.move"].create(
            self._move_values(
                picking_type_id=self.stock_picking_type.id,
                location_id=self.env.ref("stock.stock_location_suppliers").id,
                location_dest_id=self.location.id,
            )
        )
        incoming._action_confirm()
        self.product.stock_purchase_uom_id = self.env["uom.uom"].create(
            {
                "name": "New three meter pack",
                "relative_factor": 3,
                "relative_uom_id": self.meter_uom.id,
            }
        )
        self.env["report.stock.report_reception"].action_assign(
            out.ids, [100], [incoming.ids]
        )
        self.assertEqual(len(picking.move_ids), 2)
        self.assertEqual(sum(picking.move_ids.mapped("product_qty")), 200)
        remainder = picking.move_ids - out
        self.assertEqual(remainder.product_uom, self.meter_uom)
        self.assertEqual(remainder.product_uom_qty, 1)

    def _confirmed_split_picking(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.stock_picking_type_2.id,
                "location_id": self.location.id,
                "location_dest_id": self.location_dest.id,
                "move_ids": [Command.create(self._move_values(product_uom_qty=200))],
            }
        )
        picking.action_confirm()
        return picking

    def _change_to_three_meter_pack(self):
        self.product.stock_purchase_uom_id = self.env["uom.uom"].create(
            {
                "name": "Changed three meter pack",
                "relative_factor": 3,
                "relative_uom_id": self.meter_uom.id,
            }
        )

    def test_reception_unassign_keeps_split_demand(self):
        picking = self._confirmed_split_picking()
        out = picking.move_ids
        incoming = self.env["stock.move"].create(
            [
                self._move_values(
                    picking_type_id=self.stock_picking_type.id,
                    location_id=self.env.ref("stock.stock_location_suppliers").id,
                    location_dest_id=self.location.id,
                ),
                self._move_values(
                    picking_type_id=self.stock_picking_type.id,
                    location_id=self.env.ref("stock.stock_location_suppliers").id,
                    location_dest_id=self.location.id,
                ),
            ]
        )
        incoming._action_confirm(merge=False)
        report = self.env["report.stock.report_reception"]
        report.action_assign(out.ids, [200], [incoming.ids])
        self.assertEqual(len(out.move_orig_ids), 2)
        self._change_to_three_meter_pack()
        report.action_unassign(out.id, 100, incoming[0].ids)
        self.assertEqual(len(picking.move_ids), 2)
        self.assertEqual(sum(picking.move_ids.mapped("product_qty")), 200)
        self.assertTrue(
            all(move.product_uom == self.meter_uom for move in picking.move_ids)
        )

    def test_split_values_work_in_nested_picking_create(self):
        original = self._confirmed_split_picking()
        self._change_to_three_meter_pack()
        values = original.move_ids._split(100)
        nested = self.env["stock.picking"].create(
            {
                "picking_type_id": self.stock_picking_type_2.id,
                "location_id": self.location.id,
                "location_dest_id": self.location_dest.id,
                "move_ids": [Command.create(values[0])],
            }
        )
        self.assertEqual(nested.move_ids.product_uom, self.meter_uom)
        self.assertEqual(nested.move_ids.product_uom_qty, 1)
        self.assertEqual(nested.move_ids.product_qty, 100)

    def test_native_split_keeps_stock_precision_fallback(self):
        move = self.env["stock.move"].create(self._move_values(product_uom_qty=100))
        move._action_confirm()
        split_values = move._split(99.5)
        self.assertEqual(split_values[0]["product_uom"], self.cm_uom.id)
        split = self.env["stock.move"].create(split_values)
        self.assertEqual(split.product_uom, self.cm_uom)
        self.assertEqual(split.product_uom_qty, 99.5)
