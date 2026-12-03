# Copyright 2018 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import Command
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.base.tests.common import DISABLED_MAIL_CONTEXT


@tagged("-at_install", "post_install")
class TestProductSecondaryUnit(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, **DISABLED_MAIL_CONTEXT))
        # Active multiple units of measure security group for user
        cls.env.user.groups_id = [(4, cls.env.ref("uom.group_uom").id)]
        cls.StockPicking = cls.env["stock.picking"]
        cls.warehouse = cls.env.ref("stock.warehouse0")
        cls.location_supplier = cls.env.ref("stock.stock_location_suppliers")
        cls.location_stock = cls.env.ref("stock.stock_location_stock")
        cls.picking_type_in = cls.env.ref("stock.picking_type_in")
        cls.picking_type_out = cls.env.ref("stock.picking_type_out")
        cls.picking_type_out.show_operations = True

        cls.product_uom_kg = cls.env.ref("uom.product_uom_kgm")
        cls.product_uom_ton = cls.env.ref("uom.product_uom_ton")
        cls.product_uom_unit = cls.env.ref("uom.product_uom_unit")
        ProductAttribute = cls.env["product.attribute"]
        ProductAttributeValue = cls.env["product.attribute.value"]
        cls.attribute_color = ProductAttribute.create({"name": "test_color"})
        cls.attribute_value_white = ProductAttributeValue.create(
            {"name": "test_white", "attribute_id": cls.attribute_color.id}
        )
        cls.attribute_value_black = ProductAttributeValue.create(
            {"name": "test_black", "attribute_id": cls.attribute_color.id}
        )
        cls.product_template = cls.env["product.template"].create(
            {
                "name": "test",
                "uom_id": cls.product_uom_kg.id,
                "uom_po_id": cls.product_uom_kg.id,
                "type": "product",
                "secondary_uom_ids": [
                    (
                        0,
                        0,
                        {
                            "code": "A",
                            "name": "unit-500",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 0.5,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "code": "B",
                            "name": "unit-900",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 0.9,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "code": "C",
                            "name": "box 10",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 10,
                        },
                    ),
                ],
                "attribute_line_ids": [
                    (
                        0,
                        0,
                        {
                            "attribute_id": cls.attribute_color.id,
                            "value_ids": [
                                (4, cls.attribute_value_white.id),
                                (4, cls.attribute_value_black.id),
                            ],
                        },
                    )
                ],
            }
        )
        secondary_unit = cls.env["product.secondary.unit"].search(
            [("product_tmpl_id", "=", cls.product_template.id)], limit=1
        )
        cls.product_template.product_variant_ids.write(
            {"stock_secondary_uom_id": secondary_unit.id}
        )
        StockQuant = cls.env["stock.quant"]
        cls.quant_white = StockQuant.create(
            {
                "product_id": cls.product_template.product_variant_ids[0].id,
                "location_id": cls.warehouse.lot_stock_id.id,
                "quantity": 10.0,
            }
        )
        cls.quant_black = StockQuant.create(
            {
                "product_id": cls.product_template.product_variant_ids[1].id,
                "location_id": cls.warehouse.lot_stock_id.id,
                "quantity": 10.0,
            }
        )

    def test_01_stock_secondary_unit_template(self):
        # The template field mirrors its variants, so clear it on them to get
        # the template without a second unit for inventory.
        self.product_template.product_variant_ids.stock_secondary_uom_id = False
        self.assertFalse(self.product_template.stock_secondary_uom_id)
        self.assertEqual(self.product_template.secondary_unit_qty_available, 0)

    def test_02_stock_secondary_unit_variant(self):
        for variant in self.product_template.product_variant_ids.filtered(
            "product_template_attribute_value_ids"
        ):
            self.assertEqual(variant.secondary_unit_qty_available, 20)

    def test_03_stock_picking_secondary_unit(self):
        StockPicking = self.env["stock.picking"]
        product1 = self.product_template.product_variant_ids[0]
        move_vals = {
            "product_id": product1.id,
            "name": product1.display_name,
            "secondary_uom_id": product1.product_tmpl_id.secondary_uom_ids[0].id,
            "product_uom": product1.uom_id.id,
            "product_uom_qty": 10.0,
            "location_id": self.location_supplier.id,
            "location_dest_id": self.location_stock.id,
        }
        do_vals = {
            "location_id": self.location_supplier.id,
            "location_dest_id": self.location_stock.id,
            "picking_type_id": self.picking_type_in.id,
            "move_ids_without_package": [
                (0, None, move_vals),
                (0, None, move_vals),
            ],  # 2 moves
        }
        delivery_order = StockPicking.create(do_vals)
        delivery_order.action_confirm()
        # Move is merged into 1 line for both stock.move and stock.move.line
        self.assertEqual(len(delivery_order.move_ids), 1)
        self.assertEqual(len(delivery_order.move_line_ids), 1)
        # Qty merged to 20, and secondary unit qty is 40line
        uom_qty = sum(delivery_order.move_ids.mapped("product_uom_qty"))
        secondary_uom_qty = sum(
            delivery_order.move_line_ids.mapped("secondary_uom_qty")
        )
        self.assertEqual(uom_qty, 20.0)
        self.assertEqual(secondary_uom_qty, 0.0)

    def test_picking_secondary_unit(self):
        product = self.product_template.product_variant_ids[0]
        with Form(
            self.StockPicking.with_context(
                planned_picking=True,
                default_picking_type_id=self.picking_type_out.id,
            )
        ) as picking_form:
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
                self.assertEqual(move.product_uom_qty, 0.5)
                move.secondary_uom_qty = 2
                self.assertEqual(move.product_uom_qty, 1)
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[1]
                self.assertEqual(move.product_uom_qty, 1.8)
                move.product_uom_qty = 5
                self.assertAlmostEqual(move.secondary_uom_qty, 5.56, 2)
                # Change uom from stock move line
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[2]
                self.assertEqual(move.product_uom_qty, 10)
                move.product_uom = self.product_uom_ton
                self.assertAlmostEqual(move.secondary_uom_qty, 1000, 2)

        picking = picking_form.save()
        picking.action_confirm()
        with Form(picking) as picking_form:
            # Test detail operations
            with picking_form.move_line_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
                self.assertEqual(move.qty_done, 0.5)
                move.secondary_uom_qty = 2
                self.assertEqual(move.qty_done, 1)
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[1]
                self.assertEqual(move.qty_done, 1.8)
                move.qty_done = 5
                self.assertAlmostEqual(move.secondary_uom_qty, 5.56, 2)

    def test_secondary_unit_merge_move_diff_uom(self):
        product = self.product_template.product_variant_ids[0]
        with Form(
            self.StockPicking.with_context(
                planned_picking=True,
                default_picking_type_id=self.picking_type_out.id,
            )
        ) as picking_form:
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[1]
        picking = picking_form.save()
        picking.action_confirm()
        self.assertEqual(len(picking.move_ids), 2)

    def test_secondary_unit_merge_move_same_uom(self):
        product = self.product_template.product_variant_ids[0]
        with Form(
            self.StockPicking.with_context(
                planned_picking=True,
                default_picking_type_id=self.picking_type_out.id,
            )
        ) as picking_form:
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_qty = 1
                move.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
        picking = picking_form.save()
        picking.action_confirm()
        self.assertEqual(len(picking.move_ids), 1)
        self.assertEqual(picking.move_ids.secondary_uom_qty, 2)

    def test_stock_quant_secondary_uom_qty(self):
        template = self.env["product.template"].create(
            {
                "name": "test",
                "uom_id": self.product_uom_unit.id,
                "type": "product",
                "secondary_uom_ids": [
                    Command.create(
                        {
                            "code": "T",
                            "name": "unit-2",
                            "uom_id": self.product_uom_unit.id,
                            "factor": 0.5,
                        },
                    ),
                    Command.create(
                        {
                            "code": "U",
                            "name": "unit-4",
                            "uom_id": self.product_uom_unit.id,
                            "factor": 0.25,
                        },
                    ),
                ],
            }
        )
        secondary_uom_1 = template.secondary_uom_ids[0]
        secondary_uom_2 = template.secondary_uom_ids[1]
        product = template.product_variant_ids[0]
        # Test variant's secondary UoM is applied to quant
        product.stock_secondary_uom_id = secondary_uom_1
        quant = self.env["stock.quant"].create(
            {
                "location_id": self.location_stock.id,
                "product_id": product.id,
                "inventory_quantity": 10,
            }
        )
        quant.action_apply_inventory()
        self.assertEqual(quant.secondary_uom_id, secondary_uom_1)
        self.assertEqual(quant.secondary_uom_qty, 20)
        # Test template's secondary UoM syncs to variant (single-variant product)
        template.stock_secondary_uom_id = secondary_uom_2
        self.assertEqual(product.stock_secondary_uom_id, secondary_uom_2)
        self.assertEqual(quant.secondary_uom_id, secondary_uom_2)
        self.assertEqual(quant.secondary_uom_qty, 40)

    def test_stock_quant_secondary_uom_inventory_quantity(self):
        quant = self.quant_white
        self.assertEqual(quant.secondary_uom_id.factor, 0.5)
        # Counting in the secondary unit fills in the counted quantity
        quant.write({"secondary_uom_inventory_quantity": 30})
        self.assertEqual(quant.inventory_quantity, 15)
        self.assertTrue(quant.inventory_quantity_set)
        self.assertEqual(quant.inventory_diff_quantity, 5)
        # Setting the counted quantity converts back to the secondary unit
        quant.inventory_quantity = 20
        self.assertEqual(quant.secondary_uom_inventory_quantity, 40)
        # The Clear and Set buttons keep the secondary counted quantity in sync
        quant.action_set_inventory_quantity_to_zero()
        self.assertEqual(quant.secondary_uom_inventory_quantity, 0)
        quant.action_set_inventory_quantity()
        self.assertEqual(quant.secondary_uom_inventory_quantity, 20)
        # Applying a count entered in the secondary unit updates the quantity
        quant.write({"secondary_uom_inventory_quantity": 50})
        quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 25)
        self.assertEqual(quant.secondary_uom_qty, 50)

    def test_stock_quant_create_secondary_uom_inventory_quantity(self):
        self.env.user.groups_id = [
            Command.link(self.env.ref("stock.group_stock_manager").id)
        ]
        product = self.product_template.product_variant_ids[0]
        # In inventory mode the counted quantity is resolved before creation, so
        # the existing quant is updated instead of a new one being created
        quant = (
            self.env["stock.quant"]
            .with_context(inventory_mode=True)
            .create(
                {
                    "product_id": product.id,
                    "location_id": self.warehouse.lot_stock_id.id,
                    "secondary_uom_inventory_quantity": 8,
                }
            )
        )
        self.assertEqual(quant, self.quant_white)
        self.assertEqual(quant.inventory_quantity, 4)
        self.assertEqual(quant.secondary_uom_inventory_quantity, 8)

    def test_stock_quant_onchange_secondary_uom_inventory_quantity(self):
        """Counting in the secondary unit fills in the counted quantity live."""
        quant = self.quant_white
        self.assertEqual(quant.secondary_uom_id.factor, 0.5)
        res = quant.onchange(
            {
                "id": quant.id,
                "inventory_quantity": 0.0,
                "secondary_uom_inventory_quantity": 30.0,
            },
            ["secondary_uom_inventory_quantity"],
            {
                "inventory_quantity": "1",
                "secondary_uom_inventory_quantity": "1",
            },
        )
        self.assertEqual(res["value"]["inventory_quantity"], 15)

    def test_stock_quant_inventory_quantity_prevails_over_secondary(self):
        """The counted quantity prevails whenever it is submitted.

        The web client fills in ``secondary_uom_inventory_quantity`` from the
        counted quantity and sends both back on save. Converting that value
        back could alter the counted quantity the user typed, as the conversion
        is not always invertible for a secondary unit that cannot be split.
        """
        uom_case = self.env["uom.uom"].create(
            {
                "name": "Case of 12",
                "category_id": self.product_uom_unit.category_id.id,
                "uom_type": "bigger",
                "factor_inv": 12,
                "rounding": 1.0,
            }
        )
        secondary_uom_case = self.env["product.secondary.unit"].create(
            {
                "name": "case-12",
                "code": "D",
                "product_tmpl_id": self.product_template.id,
                "uom_id": uom_case.id,
                "factor": 12,
            }
        )
        quant = self.quant_white
        quant.product_id.stock_secondary_uom_id = secondary_uom_case
        # What the client shows once the user types the counted quantity
        quant.inventory_quantity = 7
        secondary = quant.secondary_uom_inventory_quantity
        self.assertEqual(secondary, 1.0)
        # What the client sends on save: both fields, secondary as computed
        quant.write(
            {
                "inventory_quantity": 7,
                "secondary_uom_inventory_quantity": secondary,
            }
        )
        self.assertEqual(quant.inventory_quantity, 7)
        # The counted quantity prevails even when the two disagree
        quant.write({"inventory_quantity": 7, "secondary_uom_inventory_quantity": 3})
        self.assertEqual(quant.inventory_quantity, 7)
        # On its own, the secondary unit still drives the count
        quant.write({"secondary_uom_inventory_quantity": 3})
        self.assertEqual(quant.inventory_quantity, 36)
        # Same precedence on creation
        self.env.user.groups_id = [
            Command.link(self.env.ref("stock.group_stock_manager").id)
        ]
        created = (
            self.env["stock.quant"]
            .with_context(inventory_mode=True)
            .create(
                {
                    "product_id": quant.product_id.id,
                    "location_id": self.warehouse.lot_stock_id.id,
                    "inventory_quantity": 7,
                    "secondary_uom_inventory_quantity": secondary,
                }
            )
        )
        self.assertEqual(created.inventory_quantity, 7)

    def test_stock_quant_independent_secondary_uom_inventory_quantity(self):
        product = self.product_template.product_variant_ids[0]
        product.stock_secondary_uom_id.dependency_type = "independent"
        quant = self.quant_white
        # An independent secondary unit has no factor relation to the product
        # unit, so it cannot be used to count
        quant.write({"secondary_uom_inventory_quantity": 30})
        self.assertEqual(quant.inventory_quantity, 0)
        quant.invalidate_recordset()
        self.assertEqual(quant.secondary_uom_inventory_quantity, 0)

    def test_stock_quant_secondary_uom_inventory_quantity_auto_apply(self):
        self.env.user.groups_id = [
            Command.link(self.env.ref("stock.group_stock_manager").id)
        ]
        quant = self.quant_white.with_context(inventory_mode=True)
        self.assertEqual(quant.secondary_uom_id.factor, 0.5)
        self.assertEqual(quant.secondary_uom_inventory_quantity_auto_apply, 20)
        # Updating the on hand quantity in the secondary unit applies it at once
        quant.write({"secondary_uom_inventory_quantity_auto_apply": 30})
        self.assertEqual(quant.quantity, 15)
        self.assertEqual(quant.secondary_uom_qty, 30)
        self.assertEqual(quant.secondary_uom_inventory_quantity_auto_apply, 30)
        # The on hand quantity still prevails whenever it is submitted
        quant.write(
            {
                "inventory_quantity_auto_apply": 12,
                "secondary_uom_inventory_quantity_auto_apply": 30,
            }
        )
        self.assertEqual(quant.quantity, 12)
        quant.invalidate_recordset()
        self.assertEqual(quant.secondary_uom_inventory_quantity_auto_apply, 24)

    def test_stock_quant_create_secondary_uom_inventory_quantity_auto_apply(self):
        self.env.user.groups_id = [
            Command.link(self.env.ref("stock.group_stock_manager").id)
        ]
        product = self.product_template.product_variant_ids[0]
        quant = (
            self.env["stock.quant"]
            .with_context(inventory_mode=True)
            .create(
                {
                    "product_id": product.id,
                    "location_id": self.warehouse.lot_stock_id.id,
                    "secondary_uom_inventory_quantity_auto_apply": 8,
                }
            )
        )
        self.assertEqual(quant, self.quant_white)
        self.assertEqual(quant.quantity, 4)
        self.assertEqual(quant.secondary_uom_inventory_quantity_auto_apply, 8)

    def test_stock_quant_onchange_secondary_uom_inventory_quantity_auto_apply(self):
        """Updating the on hand quantity in the secondary unit fills in the on
        hand quantity live."""
        quant = self.quant_white
        res = quant.onchange(
            {
                "id": quant.id,
                "inventory_quantity_auto_apply": 10.0,
                "secondary_uom_inventory_quantity_auto_apply": 30.0,
            },
            ["secondary_uom_inventory_quantity_auto_apply"],
            {
                "inventory_quantity_auto_apply": "1",
                "secondary_uom_inventory_quantity_auto_apply": "1",
            },
        )
        self.assertEqual(res["value"]["inventory_quantity_auto_apply"], 15)

    def test_stock_quant_merge_secondary_uom_qty(self):
        quant = self.quant_white
        self.assertEqual(quant.secondary_uom_qty, 20)
        # A duplicate, as concurrent updates of the same quant create
        self.env["stock.quant"].create(
            {
                "product_id": quant.product_id.id,
                "location_id": quant.location_id.id,
                "quantity": 6.0,
            }
        )
        self.env["stock.quant"]._merge_quants()
        quant.invalidate_recordset()
        self.assertEqual(quant.quantity, 16)
        self.assertEqual(quant.secondary_uom_qty, 32)

    def test_stock_quant_secondary_uom_change(self):
        quant = self.quant_white
        self.assertEqual(quant.secondary_uom_qty, 20)
        quant.secondary_uom_id.factor = 0.25
        self.assertEqual(quant.secondary_uom_qty, 40)

    def test_stock_quant_new_line_keeps_quantity(self):
        quant = self.quant_white
        quant.secondary_uom_id.factor = 12
        # Picking the product on a new line must not round the on hand
        # quantity to the secondary unit (7 units would become 12)
        quant.quantity = 7
        res = self.env["stock.quant"].onchange(
            {
                "product_id": quant.product_id.id,
                "location_id": quant.location_id.id,
            },
            ["product_id"],
            {
                "product_id": "1",
                "location_id": "1",
                "quantity": "1",
                "secondary_uom_id": "1",
                "secondary_uom_qty": "1",
            },
        )
        self.assertEqual(res["value"].get("quantity", 7), 7)
