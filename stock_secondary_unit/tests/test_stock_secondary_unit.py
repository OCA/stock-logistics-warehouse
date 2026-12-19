# Copyright 2018 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("-at_install", "post_install")
class TestProductSecondaryUnit(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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
                "type": "consu",
                "is_storable": True,
                "secondary_uom_ids": [
                    Command.create(
                        {
                            "code": "A",
                            "name": "unit-500",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 0.5,
                        },
                    ),
                    Command.create(
                        {
                            "code": "B",
                            "name": "unit-900",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 0.9,
                        },
                    ),
                    Command.create(
                        {
                            "code": "C",
                            "name": "box 10",
                            "uom_id": cls.product_uom_unit.id,
                            "factor": 10,
                        },
                    ),
                ],
                "attribute_line_ids": [
                    Command.create(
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
        # All the variants share the same second unit for inventory, so the
        # template gets it too and shows the stock of all of them (20 kg)
        self.assertEqual(
            self.product_template.stock_secondary_uom_id,
            self.product_template.product_variant_ids.stock_secondary_uom_id,
        )
        self.assertEqual(self.product_template.secondary_unit_qty_available, 40)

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
        self.assertEqual(secondary_uom_qty, 40.0)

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
        stock_move_line = picking.move_line_ids_without_package
        stock_move_line.product_id = product
        stock_move_line.product_uom_id = stock_move_line.product_id.uom_id.id
        stock_move_line.secondary_uom_qty = 1
        stock_move_line.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[0]
        self.assertEqual(stock_move_line.quantity, 0.5)
        stock_move_line.secondary_uom_qty = 2
        self.assertEqual(stock_move_line.quantity, 1)
        stock_move_line.secondary_uom_id = product.product_tmpl_id.secondary_uom_ids[1]
        self.assertEqual(stock_move_line.quantity, 1.8)
        stock_move_line.quantity = 5
        self.assertAlmostEqual(stock_move_line.secondary_uom_qty, 5.56, 2)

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

    def test_backorder_secondary_unit_independent(self):
        """An "independent" secondary unit (e.g. pieces vs. weight) must be
        split as an exact count on a backorder, never recomputed
        proportionally from the primary quantity (e.g. weight): 40 pieces
        demanded (28 kg theoretical), only 30 actually picked, weighing 22
        kg (not the 21 kg theoretical for 30 pieces) -> the backorder must
        be for exactly 10 pieces, not a weight-based estimate.
        """
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "independent",
            }
        )
        picking = self.StockPicking.create(
            {
                "location_id": self.location_supplier.id,
                "location_dest_id": self.location_stock.id,
                "picking_type_id": self.picking_type_in.id,
                "move_ids_without_package": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "secondary_uom_id": secondary_unit.id,
                            "secondary_uom_qty": 40.0,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": 28.0,
                            "location_id": self.location_supplier.id,
                            "location_dest_id": self.location_stock.id,
                        }
                    ),
                ],
            }
        )
        picking.action_confirm()
        move_line = picking.move_line_ids
        # Weigh 22 kg (less than the 28 kg demanded, so a backorder is
        # created) but only actually count 30 of the 40 pieces demanded
        move_line.quantity = 22.0
        move_line.secondary_uom_qty = 30.0
        action = picking.button_validate()
        if isinstance(action, dict):
            wizard = Form(
                self.env[action["res_model"]].with_context(**action["context"])
            ).save()
            wizard.process()
        backorder = self.StockPicking.search([("backorder_id", "=", picking.id)])
        self.assertTrue(backorder)
        self.assertEqual(picking.move_ids.secondary_uom_qty, 30.0)
        self.assertEqual(picking.move_ids.product_uom_qty, 22.0)
        self.assertEqual(backorder.move_ids.secondary_uom_qty, 10.0)

    def test_secondary_uom_qty_done(self):
        """secondary_uom_qty_done mirrors `quantity` (the primary done
        aggregate, computed from move_line_ids.quantity) - it must reflect
        what's actually counted on the lines regardless of the move's own
        demand, and follow the lines live as they change.
        """
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "secondary_priority",
            }
        )
        move = self.env["stock.move"].create(
            {
                "product_id": product.id,
                "name": product.display_name,
                "secondary_uom_id": secondary_unit.id,
                "secondary_uom_qty": 40.0,
                "product_uom": product.uom_id.id,
                "product_uom_qty": 28.0,
                "location_id": self.location_supplier.id,
                "location_dest_id": self.location_stock.id,
            }
        )
        self.assertEqual(move.secondary_uom_qty_done, 0.0)
        move._action_confirm()
        move._action_assign()
        move.move_line_ids.secondary_uom_qty = 30.0
        self.assertEqual(move.secondary_uom_qty_done, 30.0)
        # The demand is untouched - only the done aggregate follows the line.
        self.assertEqual(move.secondary_uom_qty, 40.0)

    def test_backorder_secondary_unit_secondary_priority(self):
        """ "secondary_priority" behaves like "dependent" for estimating the
        primary quantity (weight) from the secondary one (pieces) at
        creation time, but like "independent" for never recomputing pieces
        back from weight - including on a backorder split, where a naive
        write would otherwise retrigger the primary-from-secondary compute
        and clobber the real measured weight with a theoretical estimate.
        """
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "secondary_priority",
            }
        )
        picking = self.StockPicking.create(
            {
                "location_id": self.location_supplier.id,
                "location_dest_id": self.location_stock.id,
                "picking_type_id": self.picking_type_in.id,
                "move_ids_without_package": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "secondary_uom_id": secondary_unit.id,
                            "product_uom": product.uom_id.id,
                            "location_id": self.location_supplier.id,
                            "location_dest_id": self.location_stock.id,
                        }
                    ),
                ],
            }
        )
        # Setting the piece count auto-estimates the weight demand (40 *
        # 0.7), unlike "independent" which would have left it at 0. Set via
        # write() (a normal onchange/UI-driven update), not in the create()
        # vals above, since precompute doesn't reliably chain two
        # interdependent computed fields given in the same create() call.
        picking.move_ids.secondary_uom_qty = 40.0
        self.assertEqual(picking.move_ids.product_uom_qty, 28.0)
        picking.action_confirm()
        move_line = picking.move_line_ids
        # Weigh 22 kg (less than the 28 kg demanded, so a backorder is
        # created) but only actually count 30 of the 40 pieces demanded
        move_line.quantity = 22.0
        move_line.secondary_uom_qty = 30.0
        action = picking.button_validate()
        if isinstance(action, dict):
            wizard = Form(
                self.env[action["res_model"]].with_context(**action["context"])
            ).save()
            wizard.process()
        backorder = self.StockPicking.search([("backorder_id", "=", picking.id)])
        self.assertTrue(backorder)
        self.assertEqual(picking.move_ids.secondary_uom_qty, 30.0)
        # The real measured weight (22 kg) must survive the split, not get
        # overwritten by the theoretical 30 * 0.7 = 21 kg estimate.
        self.assertEqual(picking.move_ids.product_uom_qty, 22.0)
        self.assertEqual(backorder.move_ids.secondary_uom_qty, 10.0)

    def _create_pick_ship_pick(self):
        """Set up a "pick_ship" warehouse and return a reserved pick of
        28 kg / 40 pieces for a count-preserving secondary unit.
        """
        self.warehouse.delivery_steps = "pick_ship"
        pick_type = self.warehouse.pick_type_id
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "secondary_priority",
            }
        )
        self.env["stock.quant"]._update_available_quantity(
            product, pick_type.default_location_src_id, 28.0
        )
        pick = self.StockPicking.create(
            {
                "picking_type_id": pick_type.id,
                "location_id": pick_type.default_location_src_id.id,
                "location_dest_id": pick_type.default_location_dest_id.id,
                "move_ids_without_package": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "secondary_uom_id": secondary_unit.id,
                            "secondary_uom_qty": 40.0,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": 28.0,
                            "location_id": pick_type.default_location_src_id.id,
                            "location_dest_id": pick_type.default_location_dest_id.id,
                        }
                    ),
                ],
            }
        )
        pick.action_confirm()
        pick.action_assign()
        return pick

    def test_pick_ship_route_secondary_priority_survives_push_and_merge(self):
        """A "pick_ship" delivery route is pull (SO -> pick) + PUSH
        (pick -> ship), not a chain of pull rules: the ship move doesn't
        exist until the pick is validated, at which point core creates it
        via `copy()`. secondary_uom_qty has copy=False, so without a fix
        the ship move starts at 0 pieces and a weight-based fallback
        estimate fills it in - wrong, and then a second backorder pick's
        push gets silently discarded by core's move merge, which only
        knows how to sum product_uom_qty. Reproduces a real bug: an
        outgoing delivery ended up with the right kg but the wrong (or
        entirely lost) piece count after a backorder was created one step
        upstream during picking.
        """
        pick = self._create_pick_ship_pick()
        pick_move_line = pick.move_line_ids
        # Weigh 22 kg but only actually count 30 of the 40 pieces demanded
        pick_move_line.quantity = 22.0
        pick_move_line.secondary_uom_qty = 30.0
        pick.move_ids.picked = True
        action = pick.button_validate()
        if isinstance(action, dict):
            wizard = Form(
                self.env[action["res_model"]].with_context(**action["context"])
            ).save()
            wizard.process()
        pick_backorder = self.StockPicking.search([("backorder_id", "=", pick.id)])
        self.assertTrue(pick_backorder)

        ship_move = pick.move_ids.move_dest_ids
        self.assertTrue(ship_move, "The push rule should have created the ship move")
        self.assertEqual(ship_move.product_uom_qty, 22.0)
        # The pushed move must carry the real counted pieces, not a
        # weight-based estimate (22 / 0.7 = 31.43, which is what the old
        # fallback would have produced).
        self.assertEqual(ship_move.secondary_uom_qty, 30.0)

        # Now validate the backorder pick too: its push creates a second
        # ship move that core merges into the first one.
        backorder_move_line = pick_backorder.move_line_ids
        backorder_move_line.quantity = 6.0
        backorder_move_line.secondary_uom_qty = 10.0
        pick_backorder.move_ids.picked = True
        pick_backorder.button_validate()

        self.assertEqual(len(ship_move.exists()), 1)
        self.assertEqual(ship_move.product_uom_qty, 28.0)
        self.assertEqual(
            ship_move.move_orig_ids, pick.move_ids | pick_backorder.move_ids
        )
        # The merge must add the backorder's pieces too, not just its kg.
        self.assertEqual(ship_move.secondary_uom_qty, 40.0)

    def test_pick_ship_route_secondary_priority_no_backorder(self):
        """Same push route, but the user finalizes the partial pick with
        "No Backorder": the 10 uncounted pieces are never coming, and no
        split ever happens. Core leaves the pick move permanently short
        (demand 28 kg, only 22 kg done) instead of reducing its demand,
        so the move also keeps demanding the original 40 pieces - and
        pushing THAT to the ship move would send downstream a piece count
        that never physically existed. The pushed move must carry what
        was actually counted (30 pieces for 22 kg), exactly like core
        pushes the done quantity rather than the demand.
        """
        pick = self._create_pick_ship_pick()
        pick_move_line = pick.move_line_ids
        # Weigh 22 kg but only actually count 30 of the 40 pieces demanded
        pick_move_line.quantity = 22.0
        pick_move_line.secondary_uom_qty = 30.0
        pick.move_ids.picked = True
        action = pick.button_validate()
        self.assertIsInstance(action, dict)
        wizard = Form(self.env[action["res_model"]].with_context(**action["context"]))
        wizard.save().process_cancel_backorder()

        self.assertFalse(self.StockPicking.search([("backorder_id", "=", pick.id)]))
        # Core's own semantics for a cancelled backorder: the demand is
        # NOT reduced to what was done, the shortfall stays visible. The
        # secondary unit follows it instead of inventing an asymmetry.
        self.assertEqual(pick.move_ids.product_uom_qty, 28.0)
        self.assertEqual(pick.move_ids.secondary_uom_qty, 40.0)
        self.assertEqual(pick.move_ids.quantity, 22.0)

        ship_move = pick.move_ids.move_dest_ids
        self.assertTrue(ship_move, "The push rule should have created the ship move")
        self.assertEqual(ship_move.product_uom_qty, 22.0)
        # 30 counted pieces, not the pick's stale 40-piece demand.
        self.assertEqual(ship_move.secondary_uom_qty, 30.0)

    def test_pick_ship_route_secondary_priority_uncounted(self):
        """The whole demand is processed straight from the reservation
        without the operator ever touching the piece count, so the move
        lines carry no count at all. There is nothing measured to push,
        so the pushed move falls back to the demand (40 pieces for the
        full 28 kg) rather than shipping zero pieces.
        """
        pick = self._create_pick_ship_pick()
        self.assertEqual(pick.move_line_ids.quantity, 28.0)
        self.assertEqual(pick.move_line_ids.secondary_uom_qty, 0.0)
        self.assertTrue(pick.button_validate())

        ship_move = pick.move_ids.move_dest_ids
        self.assertTrue(ship_move, "The push rule should have created the ship move")
        self.assertEqual(ship_move.product_uom_qty, 28.0)
        self.assertEqual(ship_move.secondary_uom_qty, 40.0)

    def _check_uncounted_receipt_backorder(self, dependency_type, cancel=False):
        self.warehouse.reception_steps = "two_steps"
        product = self.product_template.product_variant_ids[0]
        secondary_unit = product.product_tmpl_id.secondary_uom_ids[0]
        secondary_unit.write({"dependency_type": dependency_type, "factor": 10})
        picking_type = self.warehouse.in_type_id
        location_dest = picking_type.default_location_dest_id
        picking = self.StockPicking.create(
            {
                "picking_type_id": picking_type.id,
                "location_id": picking_type.default_location_src_id.id,
                "location_dest_id": picking_type.default_location_dest_id.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.display_name,
                            "product_id": product.id,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": 20,
                            "secondary_uom_id": secondary_unit.id,
                            "secondary_uom_qty": 2,
                            "location_id": picking_type.default_location_src_id.id,
                            "location_dest_id": location_dest.id,
                        }
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.move_ids.quantity = 10
        self.assertEqual(picking.move_line_ids.secondary_uom_qty, 0)
        action = picking.button_validate()
        wizard = Form(
            self.env[action["res_model"]].with_context(**action["context"])
        ).save()
        if cancel:
            wizard.process_cancel_backorder()
            self.assertFalse(
                self.StockPicking.search([("backorder_id", "=", picking.id)])
            )
            self.assertEqual(picking.move_ids.move_dest_ids.product_uom_qty, 10)
            self.assertEqual(picking.move_ids.move_dest_ids.secondary_uom_qty, 1)
            self.assertEqual(picking.move_line_ids.secondary_uom_qty, 0)
            return
        wizard.process()
        backorder = self.StockPicking.search([("backorder_id", "=", picking.id)])
        self.assertEqual(backorder.move_ids.product_uom_qty, 10)
        self.assertEqual(backorder.move_ids.secondary_uom_qty, 1)
        next_move = picking.move_ids.move_dest_ids
        self.assertEqual(next_move.product_uom_qty, 10)
        self.assertEqual(next_move.secondary_uom_qty, 1)
        self.assertEqual(picking.move_line_ids.secondary_uom_qty, 0)
        backorder.button_validate()
        self.assertEqual(next_move.product_uom_qty, 20)
        self.assertEqual(next_move.secondary_uom_qty, 2)
        self.assertEqual(backorder.move_line_ids.secondary_uom_qty, 0)

    def test_uncounted_receipt_backorder_secondary_priority(self):
        self._check_uncounted_receipt_backorder("secondary_priority")

    def test_uncounted_receipt_backorder_independent(self):
        self._check_uncounted_receipt_backorder("independent")

    def test_uncounted_receipt_cancel_backorder(self):
        self._check_uncounted_receipt_backorder("secondary_priority", cancel=True)

    def _create_confirmed_picking_out(self, secondary_unit, secondary_uom_qty, qty):
        product = self.product_template.product_variant_ids[0]
        with Form(
            self.StockPicking.with_context(
                planned_picking=True,
                default_picking_type_id=self.picking_type_out.id,
            )
        ) as picking_form:
            with picking_form.move_ids_without_package.new() as move:
                move.product_id = product
                move.secondary_uom_id = secondary_unit
                move.secondary_uom_qty = secondary_uom_qty
                move.product_uom_qty = qty
        picking = picking_form.save()
        picking.action_confirm()
        return picking

    def _add_moves_to_picking(self, picking, secondary_unit, quantities):
        """Lines added to a confirmed picking are confirmed when it is saved"""
        product = self.product_template.product_variant_ids[0]
        StockMove = self.env["stock.move"]
        previous_moves = StockMove.search([("product_id", "=", product.id)])
        with Form(picking) as picking_form:
            for secondary_uom_qty, qty in quantities:
                with picking_form.move_ids_without_package.new() as move:
                    move.product_id = product
                    move.secondary_uom_id = secondary_unit
                    move.secondary_uom_qty = secondary_uom_qty
                    move.product_uom_qty = qty
        # Absorbed negative moves are removed, the remaining ones are returned
        return StockMove.search([("product_id", "=", product.id)]) - previous_moves

    def test_secondary_unit_merge_negative_move_dependent(self):
        secondary_unit = self.product_template.secondary_uom_ids[0]
        picking = self._create_confirmed_picking_out(secondary_unit, 10, 5)
        # Decrease demand as a confirmed sale order line does
        self._add_moves_to_picking(picking, secondary_unit, [(-2, -1)])
        self.assertEqual(len(picking.move_ids), 1)
        self.assertEqual(picking.move_ids.product_uom_qty, 4)
        self.assertEqual(picking.move_ids.secondary_uom_qty, 8)

    def test_secondary_unit_merge_negative_moves_count_preserving(self):
        """Absorbing a negative move (e.g. a decreased sale order line) into a
        positive one is a separate code path in core from the ordinary
        positive-move merge: it only rebalances product_uom_qty, so the count
        must be rebalanced here.
        """
        secondary_unit = self.product_template.secondary_uom_ids[0]
        for dependency_type in ("independent", "secondary_priority"):
            with self.subTest(dependency_type=dependency_type):
                secondary_unit.dependency_type = dependency_type
                picking = self._create_confirmed_picking_out(secondary_unit, 20, 14)
                self._add_moves_to_picking(
                    picking, secondary_unit, [(-3, -2), (-1, -1)]
                )
                self.assertEqual(len(picking.move_ids), 1)
                self.assertEqual(picking.move_ids.product_uom_qty, 11)
                self.assertEqual(picking.move_ids.secondary_uom_qty, 16)

    def test_secondary_unit_negative_move_count_preserving_return(self):
        secondary_unit = self.product_template.secondary_uom_ids[0]
        for dependency_type in ("independent", "secondary_priority"):
            with self.subTest(dependency_type=dependency_type):
                secondary_unit.dependency_type = dependency_type
                picking = self._create_confirmed_picking_out(secondary_unit, 10, 5)
                # Decrease more than the pending demand, so the remaining is
                # returned
                return_move = self._add_moves_to_picking(
                    picking, secondary_unit, [(-12, -6)]
                )
                self.assertEqual(picking.move_ids.state, "cancel")
                self.assertNotEqual(return_move.picking_id, picking)
                self.assertEqual(return_move.location_dest_id, self.location_stock)
                self.assertEqual(return_move.product_uom_qty, 1)
                self.assertEqual(return_move.secondary_uom_qty, 2)

    def test_prepare_procurement_values_propagates_secondary_unit(self):
        """A move-triggered procurement (a pull chain, e.g. a 2-step
        reception or an internal MTO replenishment) must carry the
        secondary unit forward into the values used to create the next
        move - stock.rule only actually copies keys a
        _get_custom_move_fields() override whitelists (e.g.
        sale_stock_secondary_unit's), but the base values dict itself
        must offer them regardless of which downstream module is
        installed.
        """
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "secondary_priority",
            }
        )
        move = self.env["stock.move"].create(
            {
                "product_id": product.id,
                "name": product.display_name,
                "secondary_uom_id": secondary_unit.id,
                "secondary_uom_qty": 12.0,
                "product_uom": product.uom_id.id,
                "product_uom_qty": 8.4,
                "location_id": self.location_supplier.id,
                "location_dest_id": self.location_stock.id,
            }
        )
        values = move._prepare_procurement_values()
        self.assertEqual(values["secondary_uom_id"], secondary_unit.id)
        self.assertEqual(values["secondary_uom_qty"], 12.0)

    def test_merge_moves_fields_merge_extra_keeps_single_demand(self):
        """When a PO/SO line's primary quantity is increased on an
        already-confirmed order, core creates a second, incremental move
        for just the delta and merges it into the existing one via
        merge_into with a merge_extra context flag -
        _merge_moves_fields() must then keep the surviving move's own
        secondary_uom_qty (already the full, correct demand), not sum
        both moves' secondary_uom_qty together (which would
        double-count). This regressed once in production (TT59838:
        "secondary uom qty is accumulated when only product_uom_qty is
        changed") - the merge_extra guard here is what prevents it from
        happening again.
        """
        product = self.product_template.product_variant_ids[0]
        secondary_unit = self.env["product.secondary.unit"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "code": "PZ",
                "name": "piece",
                "uom_id": self.product_uom_unit.id,
                "factor": 0.7,
                "dependency_type": "secondary_priority",
            }
        )
        move_vals = {
            "product_id": product.id,
            "name": product.display_name,
            "secondary_uom_id": secondary_unit.id,
            "secondary_uom_qty": 20.0,
            "product_uom": product.uom_id.id,
            "product_uom_qty": 14.0,
            "location_id": self.location_supplier.id,
            "location_dest_id": self.location_stock.id,
        }
        existing_move = self.env["stock.move"].create(move_vals)
        delta_move = self.env["stock.move"].create(move_vals)
        moves = existing_move | delta_move
        vals = moves.with_context(merge_extra=True)._merge_moves_fields()
        self.assertEqual(vals["secondary_uom_qty"], moves[0].secondary_uom_qty)
        self.assertEqual(vals["secondary_uom_qty"], 20.0)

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

    def test_aggregated_secondary_qty(self):
        """The delivery slip sums the secondary qty per secondary unit."""
        product = self.product_template.product_variant_ids[0]
        secondary_units = product.secondary_uom_ids
        customers = self.env.ref("stock.stock_location_customers")
        picking = self.StockPicking.create(
            {
                "picking_type_id": self.picking_type_out.id,
                "location_id": self.location_stock.id,
                "location_dest_id": customers.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.display_name,
                            "product_id": product.id,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": qty,
                            "secondary_uom_id": secondary_unit.id,
                            "location_id": self.location_stock.id,
                            "location_dest_id": customers.id,
                        }
                    )
                    for qty, secondary_unit in [
                        (3.0, secondary_units[0]),
                        (1.8, secondary_units[1]),
                    ]
                ],
            }
        )
        picking.action_assign()
        self.env["stock.move.line"].create(
            {
                "move_id": picking.move_ids[0].id,
                "picking_id": picking.id,
                "product_id": product.id,
                "product_uom_id": product.uom_id.id,
                "location_id": self.location_stock.id,
                "location_dest_id": customers.id,
                "secondary_uom_qty": 2.0,
            }
        )
        aggregated = picking.move_line_ids._get_aggregated_product_quantities()
        self.assertEqual(
            {
                v["secondary_uom_id"]: v["secondary_uom_qty"]
                for v in aggregated.values()
            },
            {secondary_units[0]: 8.0, secondary_units[1]: 2.0},
        )

    def _create_template_with_secondary_units(self, **vals):
        return self.env["product.template"].create(
            {
                "name": "test secondary units",
                "uom_id": self.product_uom_kg.id,
                "uom_po_id": self.product_uom_kg.id,
                "is_storable": True,
                "secondary_uom_ids": [
                    Command.create(
                        {
                            "name": "box 4",
                            "uom_id": self.product_uom_unit.id,
                            "factor": 4,
                        },
                    ),
                    Command.create(
                        {
                            "name": "box 2",
                            "uom_id": self.product_uom_unit.id,
                            "factor": 2,
                        },
                    ),
                ],
                **vals,
            }
        )

    def test_template_stock_secondary_uom_reaches_variants(self):
        template = self.product_template
        box_10 = template.secondary_uom_ids.filtered(lambda u: u.code == "C")
        template.stock_secondary_uom_id = box_10
        self.assertEqual(template.product_variant_ids.stock_secondary_uom_id, box_10)
        # Variants with distinct units leave the template without any
        white, black = template.product_variant_ids
        black.stock_secondary_uom_id = template.secondary_uom_ids[0]
        self.assertFalse(template.stock_secondary_uom_id)
        self.assertEqual(white.stock_secondary_uom_id, box_10)
        template.stock_secondary_uom_id = False
        self.assertFalse(template.product_variant_ids.stock_secondary_uom_id)
        # Also when given on creation, before the variant exists
        secondary_uom = self._create_template_with_secondary_units().secondary_uom_ids[
            0
        ]
        template = self._create_template_with_secondary_units(
            stock_secondary_uom_id=secondary_uom.id
        )
        self.assertEqual(
            template.product_variant_id.stock_secondary_uom_id, secondary_uom
        )

    def test_new_variants_get_template_stock_secondary_uom(self):
        template = self._create_template_with_secondary_units()
        box_4 = template.secondary_uom_ids[0]
        template.stock_secondary_uom_id = box_4
        template.attribute_line_ids = [
            Command.create(
                {
                    "attribute_id": self.attribute_color.id,
                    "value_ids": [Command.set(self.attribute_value_white.ids)],
                }
            )
        ]
        template.attribute_line_ids.value_ids += self.attribute_value_black
        self.assertEqual(len(template.product_variant_ids), 2)
        for variant in template.product_variant_ids:
            self.assertEqual(variant.stock_secondary_uom_id, box_4)
        self.assertEqual(template.stock_secondary_uom_id, box_4)
        # A unit of a specific variant is not given to the new ones
        variants = template.product_variant_ids
        template.stock_secondary_uom_id = self.env["product.secondary.unit"].create(
            {
                "name": "white box",
                "product_tmpl_id": template.id,
                "product_id": variants[0].id,
                "uom_id": self.product_uom_unit.id,
                "factor": 3,
            }
        )
        template.attribute_line_ids.value_ids += self.env[
            "product.attribute.value"
        ].create({"name": "test_red", "attribute_id": self.attribute_color.id})
        red = template.product_variant_ids - variants
        self.assertEqual(len(red), 1)
        self.assertFalse(red.stock_secondary_uom_id)

    def test_product_catalog_secondary_unit_qty_available(self):
        arch = self.env["product.product"].get_views(
            [(self.env.ref("product.product_view_kanban_catalog").id, "kanban")]
        )["views"]["kanban"]["arch"]
        self.assertIn('name="secondary_unit_qty_available"', arch)
        self.assertIn('name="stock_secondary_uom_id"', arch)
        # Usually set on the template, from its form or an import
        template = self._create_template_with_secondary_units()
        template.stock_secondary_uom_id = template.secondary_uom_ids[0]
        product = template.product_variant_id
        self.env["stock.quant"].create(
            {
                "product_id": product.id,
                "location_id": self.warehouse.lot_stock_id.id,
                "quantity": 10.0,
            }
        )
        self.assertEqual(product.secondary_unit_qty_available, 2.5)

    def test_archived_template_keeps_stock_secondary_uom(self):
        template = self._create_template_with_secondary_units()
        box_4, box_2 = template.secondary_uom_ids
        template.stock_secondary_uom_id = box_4
        template.action_archive()
        variant = template.with_context(active_test=False).product_variant_ids
        self.assertEqual(variant.stock_secondary_uom_id, box_4)
        # Recomputing it (e.g. on a module update) does not empty it
        self.env.add_to_compute(template._fields["stock_secondary_uom_id"], template)
        template.flush_recordset(["stock_secondary_uom_id"])
        self.assertEqual(template.stock_secondary_uom_id, box_4)
        template.stock_secondary_uom_id = box_2
        self.assertEqual(variant.stock_secondary_uom_id, box_2)
        self.assertEqual(template.stock_secondary_uom_id, box_2)

    def test_archived_variant_recomputes_template_stock_secondary_uom(self):
        template = self.product_template
        white, black = template.product_variant_ids
        black.stock_secondary_uom_id = template.secondary_uom_ids[1]
        self.assertFalse(template.stock_secondary_uom_id)
        # Only the active variants count
        black.action_archive()
        self.assertEqual(template.stock_secondary_uom_id, white.stock_secondary_uom_id)
        # But setting a new one warns about the archived one, which is written too
        self.assertIn("warning", template.onchange_stock_secondary_uom_id())

    def test_reactivated_variant_gets_template_stock_secondary_uom(self):
        template = self.product_template
        white, black = template.product_variant_ids
        black.action_archive()
        box_10 = template.secondary_uom_ids.filtered(lambda u: u.code == "C")
        template.stock_secondary_uom_id = box_10
        black.action_unarchive()
        self.assertEqual(black.stock_secondary_uom_id, box_10)
        self.assertEqual(template.stock_secondary_uom_id, box_10)

    def _create_delivery_two_variants(self, white_qty, black_qty):
        """Delivery of both variants in their first secondary unit."""
        white, black = self.product_template.product_variant_ids
        customers = self.env.ref("stock.stock_location_customers")
        picking = self.StockPicking.create(
            {
                "picking_type_id": self.picking_type_out.id,
                "location_id": self.location_stock.id,
                "location_dest_id": customers.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.display_name,
                            "product_id": product.id,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": qty,
                            "secondary_uom_id": product.secondary_uom_ids[0].id,
                            "location_id": self.location_stock.id,
                            "location_dest_id": customers.id,
                        }
                    )
                    for product, qty in [(white, white_qty), (black, black_qty)]
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        return picking

    def _render_delivery_slip(self, picking):
        return self.env["ir.actions.report"]._render_qweb_html(
            "stock.report_deliveryslip", picking.ids
        )[0]

    def test_delivery_slip_secondary_qty_with_packages(self):
        picking = self._create_delivery_two_variants(10.0, 5.0)
        white_move, black_move = picking.move_ids
        # 6 kg of white and all the black go in a package, 4 kg of white loose
        white_move.move_line_ids.quantity = 6.0
        picking.move_ids.picked = True
        package = picking.action_put_in_pack()
        loose_line = self.env["stock.move.line"].create(
            {
                "move_id": white_move.id,
                "picking_id": picking.id,
                "product_id": white_move.product_id.id,
                "product_uom_id": white_move.product_uom.id,
                "location_id": self.location_stock.id,
                "location_dest_id": white_move.location_dest_id.id,
                "quantity": 4.0,
                "picked": True,
            }
        )
        picking.button_validate()
        self.assertEqual(picking.state, "done")
        self.assertTrue(self._render_delivery_slip(picking))
        # Factor 0.5: 2 units per kg
        packed = picking.move_line_ids.filtered("result_package_id")
        self.assertEqual(packed.result_package_id, package)
        self.assertEqual(
            {
                v["product"]: v["secondary_uom_qty"]
                for v in packed._get_aggregated_product_quantities(strict=True).values()
            },
            {white_move.product_id: 12.0, black_move.product_id: 10.0},
        )
        loose = picking.move_line_ids._get_aggregated_product_quantities(
            except_package=True
        )
        self.assertEqual(
            [(v["product"], v["secondary_uom_qty"]) for v in loose.values()],
            [(white_move.product_id, loose_line.secondary_uom_qty)],
        )
        self.assertEqual(loose_line.secondary_uom_qty, 8.0)

    def test_delivery_slip_secondary_qty_cancelled_move(self):
        picking = self._create_delivery_two_variants(10.0, 5.0)
        white_move, black_move = picking.move_ids
        black_move._do_unreserve()
        white_move.picked = True
        action = picking.button_validate()
        wizard = Form(
            self.env[action["res_model"]].with_context(**action["context"])
        ).save()
        wizard.process_cancel_backorder()
        self.assertEqual(black_move.state, "cancel")
        self.assertTrue(self._render_delivery_slip(picking))
        aggregated = picking.move_line_ids._get_aggregated_product_quantities()
        self.assertEqual(
            {v["product"]: v["secondary_uom_qty"] for v in aggregated.values()},
            {white_move.product_id: 20.0, black_move.product_id: 0.0},
        )

    def test_pick_from_quant(self):
        """Picking a quant in the detailed operations fills the quantity"""
        product = self.env["product.product"].create(
            {"name": "Product without secondary unit", "is_storable": True}
        )
        quant = self.env["stock.quant"].create(
            {
                "product_id": product.id,
                "location_id": self.location_stock.id,
                "quantity": 10.0,
            }
        )
        move = self.env["stock.move"].create(
            {
                "name": product.name,
                "product_id": product.id,
                "product_uom": product.uom_id.id,
                "product_uom_qty": 4.0,
                "location_id": self.location_stock.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
            }
        )
        move._action_confirm()
        move_form = Form(move, view="stock.view_stock_move_operations")
        with move_form.move_line_ids.new() as move_line:
            move_line.quant_id = quant
        move = move_form.save()
        self.assertEqual(move.move_line_ids.quantity, 4.0)
