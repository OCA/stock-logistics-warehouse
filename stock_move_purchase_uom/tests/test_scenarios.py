# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import Form, new_test_user

from .test_common import TestCommon


class TestPurchaseUnitScenarios(TestCommon):
    def _move_values(self, **values):
        return {
            "product_id": self.product.id,
            "product_uom": self.cm_uom.id,
            "product_uom_qty": 100,
            "picking_type_id": self.stock_picking_type_2.id,
            "location_id": self.location.id,
            "location_dest_id": self.location_dest.id,
            **values,
        }

    def _inventory_user(self):
        return new_test_user(
            self.env,
            login="purchase-unit-inventory-user",
            groups="stock.group_stock_user,uom.group_uom",
            company_id=self.env.company.id,
            company_ids=[Command.set(self.env.company.ids)],
        )

    def test_disabled_option_preserves_unit_and_quantity(self):
        for quantity in (0, 0.4, 100):
            with self.subTest(quantity=quantity):
                move = self.env["stock.move"].create(
                    self._move_values(
                        picking_type_id=self.stock_picking_type.id,
                        product_uom_qty=quantity,
                    )
                )
                self.assertEqual(move.product_uom, self.cm_uom)
                self.assertEqual(move.product_uom_qty, quantity)

    def test_form_product_and_operation_type_changes(self):
        other = self.env["product.product"].create(
            {
                "name": "Units purchased by dozen",
                "is_storable": True,
                "categ_id": self.category.id,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "stock_purchase_uom_id": self.env.ref("uom.product_uom_dozen").id,
            }
        )
        picking = Form(self.env["stock.picking"])
        picking.partner_id = self.partner
        picking.picking_type_id = self.stock_picking_type_2
        picking.location_id = self.location
        picking.location_dest_id = self.location_dest
        with picking.move_ids.new() as line:
            line.product_id = self.product
            self.assertEqual(line.product_uom, self.meter_uom)
            line.product_id = other
            self.assertEqual(line.product_uom, other.stock_purchase_uom_id)
            line.product_uom_qty = 2
        picking.picking_type_id = self.stock_picking_type
        with picking.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, other.uom_id)
            self.assertEqual(line.product_uom_qty, 24)
        picking.picking_type_id = self.stock_picking_type_2
        with picking.move_ids.edit(0) as line:
            self.assertEqual(line.product_uom, other.stock_purchase_uom_id)
            self.assertEqual(line.product_uom_qty, 2)

    def test_zero_quantity_and_missing_operation(self):
        self.assertEqual(
            self.stock_picking_type_2.purchase_uom_rounding_method, "HALF-UP"
        )
        move = self.env["stock.move"].create(self._move_values(product_uom_qty=0))
        self.assertEqual(move.product_uom, self.meter_uom)
        self.assertEqual(move.product_uom_qty, 0)
        values = self._move_values()
        values.pop("picking_type_id")
        plain = self.env["stock.move"].create(values)
        self.assertFalse(plain.picking_type_id)
        self.assertEqual(plain.product_uom, self.cm_uom)
        self.assertEqual(plain.product_uom_qty, 100)

    def test_batch_products_and_operation_types(self):
        unit = self.env.ref("uom.product_uom_unit")
        dozen = self.env.ref("uom.product_uom_dozen")
        other = self.env["product.product"].create(
            {
                "name": "Batch product",
                "is_storable": True,
                "categ_id": self.category.id,
                "uom_id": unit.id,
                "stock_purchase_uom_id": dozen.id,
            }
        )
        moves = self.env["stock.move"].create(
            [
                self._move_values(),
                self._move_values(
                    product_id=other.id, product_uom=unit.id, product_uom_qty=36
                ),
                self._move_values(picking_type_id=self.stock_picking_type.id),
            ]
        )
        self.assertEqual(moves.mapped("product_uom_qty"), [1, 3, 100])
        self.assertEqual(moves[0].product_uom, self.meter_uom)
        self.assertEqual(moves[1].product_uom, dozen)
        self.assertEqual(moves[2].product_uom, self.cm_uom)

    def test_conversion_keeps_real_quant_reservation(self):
        self.env["stock.quant"]._update_available_quantity(
            self.product, self.location, 200
        )
        original = self.env["stock.move"].create(
            self._move_values(
                picking_type_id=self.stock_picking_type.id, product_uom_qty=70
            )
        )
        original._action_confirm()
        original._action_assign()
        line = original.move_line_ids
        self.assertEqual(len(line), 1)
        self.assertEqual(line.quantity, 70)
        quant = self.env["stock.quant"].search(
            [
                ("product_id", "=", self.product.id),
                ("location_id", "=", self.location.id),
            ]
        )
        self.assertEqual(quant.reserved_quantity, 70)
        converted = self.env["stock.move"].create(
            self._move_values(
                product_uom_qty=30,
                state="assigned",
                move_line_ids=[Command.link(line.id)],
            )
        )
        self.assertEqual(line.move_id, converted)
        self.assertEqual(line.product_uom_id, self.cm_uom)
        self.assertEqual(line.quantity, 70)
        self.assertEqual(quant.reserved_quantity, 70)
        self.assertEqual(converted.product_uom_qty, 0.3)
        self.assertEqual(converted.quantity, 0.7)

    def test_warehouse_and_company_isolation(self):
        warehouse = self.env.ref("stock.warehouse0")
        second = self.env["stock.warehouse"].create(
            {
                "name": "Second unit warehouse",
                "code": "UOM2",
                "company_id": self.env.company.id,
            }
        )
        company = self.env["res.company"].create({"name": "Other unit company"})
        foreign = self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)], limit=1
        )
        self.assertTrue(foreign)
        warehouse.int_type_id.use_purchase_uom = True
        second.int_type_id.use_purchase_uom = False
        foreign.int_type_id.use_purchase_uom = False
        created = self.env["stock.move"]
        for wh in (warehouse, second, foreign):
            destination = self.env["stock.location"].create(
                {
                    "name": "Unit destination",
                    "location_id": wh.lot_stock_id.id,
                    "company_id": wh.company_id.id,
                }
            )
            move = (
                self.env["stock.move"]
                .with_company(wh.company_id)
                .create(
                    self._move_values(
                        picking_type_id=wh.int_type_id.id,
                        company_id=wh.company_id.id,
                        location_id=wh.lot_stock_id.id,
                        location_dest_id=destination.id,
                    )
                )
            )
            created |= move
        self.assertEqual(created.mapped("product_uom_qty"), [1, 100, 100])
        self.assertEqual(created[0].product_uom, self.meter_uom)
        self.assertEqual(created[1].product_uom, self.cm_uom)
        self.assertEqual(created[2].product_uom, self.cm_uom)
        self.assertEqual(created[2].company_id, company)
        user = self._inventory_user()
        with self.assertRaises(AccessError), self.cr.savepoint():
            created[2].with_user(user).read(["product_uom_qty"])

    def _receipt(self, user=None):
        warehouse = self.env.ref("stock.warehouse0")
        warehouse.in_type_id.use_purchase_uom = True
        model = self.env["stock.picking"]
        if user:
            model = model.with_user(user)
        picking = model.create(
            {
                "picking_type_id": warehouse.in_type_id.id,
                "partner_id": self.partner.id,
                "location_id": self.env.ref("stock.stock_location_suppliers").id,
                "location_dest_id": warehouse.lot_stock_id.id,
                "move_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom": self.cm_uom.id,
                            "product_uom_qty": 200,
                            "location_id": self.env.ref(
                                "stock.stock_location_suppliers"
                            ).id,
                            "location_dest_id": warehouse.lot_stock_id.id,
                        }
                    )
                ],
            }
        )
        self.assertEqual(picking.move_ids.product_uom, self.meter_uom)
        self.assertEqual(picking.move_ids.product_uom_qty, 2)
        picking.action_confirm()
        picking.move_ids.quantity = 2
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, warehouse.lot_stock_id
            ),
            200,
        )
        return picking

    def test_inventory_user_receipt_without_configuration_rights(self):
        user = self._inventory_user()
        self.assertFalse(user.has_group("stock.group_stock_manager"))
        self._receipt(user=user)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.stock_picking_type_2.with_user(user).write({"use_purchase_uom": False})
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.product.with_user(user).write({"stock_purchase_uom_id": False})

    def test_receipt_and_internal_transfer_stock_quantities(self):
        receipt = self._receipt()
        warehouse = self.env.ref("stock.warehouse0")
        warehouse.int_type_id.use_purchase_uom = True
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": warehouse.int_type_id.id,
                "location_id": warehouse.lot_stock_id.id,
                "location_dest_id": self.location_dest.id,
                "move_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom": self.cm_uom.id,
                            "product_uom_qty": 100,
                            "location_id": warehouse.lot_stock_id.id,
                            "location_dest_id": self.location_dest.id,
                        }
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        self.assertEqual(picking.move_ids.product_uom, self.meter_uom)
        self.assertEqual(picking.move_ids.quantity, 1)
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        self.assertEqual(receipt.state, "done")
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, warehouse.lot_stock_id
            ),
            100,
        )
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.location_dest
            ),
            100,
        )

    def test_completed_receipt_partial_return(self):
        receipt = self._receipt()
        wizard = self.env["stock.return.picking"].create({"picking_id": receipt.id})
        self.assertEqual(len(wizard.product_return_moves), 1)
        wizard.product_return_moves.quantity = 1
        returned = wizard._create_return()
        self.assertEqual(returned.move_ids.product_uom, self.meter_uom)
        self.assertEqual(returned.move_ids.product_uom_qty, 1)
        returned.move_ids.quantity = 1
        returned.move_ids.picked = True
        returned.with_context(skip_backorder=True).button_validate()
        self.assertEqual(returned.state, "done")
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, receipt.location_dest_id
            ),
            100,
        )

    def test_disabled_option_keeps_backorder_unit(self):
        supplier = self.env.ref("stock.stock_location_suppliers")
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.stock_picking_type.id,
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
