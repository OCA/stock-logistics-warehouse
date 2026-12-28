# Copyright 2025 Camptocamp SA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl)

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestDeliverySteps(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env["stock.warehouse"].create(
            {"name": "TEST", "code": "TEST"}
        )
        cls.customers_location = cls.env.ref("stock.stock_location_customers")
        cls.product = cls.env["product.product"].create(
            {"name": "TEST", "is_storable": True}
        )
        # Put some stock
        cls.env["stock.quant"]._update_available_quantity(
            cls.product,
            cls.warehouse.lot_stock_id,
            10,
        )

    def _run_procurement(self, product, qty):
        moves_before = self.env["stock.move"].search([])
        uom = product.uom_id
        proc_qty, proc_uom = uom._adjust_uom_quantities(qty, uom)
        today = fields.Date.today()
        values = {
            "date_planned": today,
            "date_deadline": today,
            "warehouse_id": self.warehouse or False,
            "company_id": self.company,
        }
        procurement = self.env["stock.rule"].Procurement(
            product,
            proc_qty,
            proc_uom,
            self.customers_location,
            product.name,
            "PROC TEST",
            self.company,
            values,
        )
        self.env["stock.rule"].run([procurement])
        moves_after = self.env["stock.move"].search([])
        return moves_after - moves_before

    def _validate_picking(self, picking):
        picking.move_line_ids.write({"picked": True})
        picking._action_done()

    def test_delivery_pick_ship_with_pull_rules(self):
        """Test delivery pull rules with pick+ship configuration."""
        # Configure warehouse with pick+ship and delivery pull rules
        self.warehouse.write({"delivery_steps": "pick_ship", "delivery_pull": True})
        # Create chained delivery moves through a procurement
        moves = self._run_procurement(self.product, 10)
        # We get ship and pick moves
        self.assertEqual(len(moves), 2)
        ship_move, pick_move = moves
        self.assertEqual(ship_move.picking_type_id.code, "outgoing")
        self.assertEqual(ship_move.picking_type_id, self.warehouse.out_type_id)
        self.assertEqual(pick_move.picking_type_id.code, "internal")
        self.assertEqual(pick_move.picking_type_id, self.warehouse.pick_type_id)
        # Both are chained
        self.assertEqual(ship_move.move_orig_ids, pick_move)
        self.assertEqual(pick_move.move_dest_ids, ship_move)
        self.assertEqual(pick_move.state, "assigned")
        self.assertEqual(ship_move.state, "waiting")
        # Validating the first move makes the next one available
        self._validate_picking(pick_move.picking_id)
        self.assertEqual(pick_move.state, "done")
        self.assertEqual(ship_move.state, "assigned")
        self._validate_picking(ship_move.picking_id)
        self.assertEqual(ship_move.state, "done")

    def test_enable_pull_preserves_pending_native_delivery(self):
        """Enabling pull rules must not strand an existing native delivery."""
        self.warehouse.delivery_steps = "pick_ship"
        for enable_pull in (False, True):
            with self.subTest(enable_pull=enable_pull):
                self.warehouse.delivery_pull = False
                moves = self._run_procurement(self.product, 3)
                self.assertEqual(len(moves), 1)
                pick_move = moves
                self.assertEqual(pick_move.picking_type_id, self.warehouse.pick_type_id)
                self.assertEqual(pick_move.location_id, self.warehouse.lot_stock_id)
                self.assertEqual(
                    pick_move.location_dest_id, self.warehouse.wh_output_stock_loc_id
                )
                self.assertEqual(pick_move.state, "assigned")
                self.assertFalse(pick_move.move_dest_ids)

                if enable_pull:
                    rules = self.warehouse.delivery_route_id.rule_ids
                    with self.assertRaisesRegex(
                        UserError, "Complete or cancel pending picking"
                    ):
                        self.warehouse.delivery_pull = True
                    self.assertFalse(self.warehouse.delivery_pull)
                    self.assertEqual(self.warehouse.delivery_route_id.rule_ids, rules)

                self._validate_picking(pick_move.picking_id)
                self.assertEqual(pick_move.state, "done")
                ship_move = pick_move.move_dest_ids
                self.assertEqual(
                    len(ship_move),
                    1,
                    "A pending delivery must retain the rules needed to create "
                    "its customer transfer.",
                )
                self.assertEqual(ship_move.picking_type_id, self.warehouse.out_type_id)
                self.assertEqual(
                    ship_move.location_id, self.warehouse.wh_output_stock_loc_id
                )
                self.assertEqual(ship_move.location_dest_id, self.customers_location)
                self.assertEqual(ship_move.company_id, self.warehouse.company_id)
                self.assertEqual(ship_move.product_uom_qty, 3)
                self.assertEqual(ship_move.move_orig_ids, pick_move)
                self.assertEqual(ship_move.state, "assigned")
                self._validate_picking(ship_move.picking_id)
                self.assertEqual(ship_move.state, "done")
                if enable_pull:
                    self.warehouse.delivery_pull = True
                    self.assertTrue(self.warehouse.delivery_pull)

    def test_enable_pull_with_existing_delivery_chain(self):
        self.warehouse.write({"delivery_steps": "pick_ship", "delivery_pull": True})
        moves = self._run_procurement(self.product, 3)
        pick_move = moves.filtered(
            lambda move: move.picking_type_id == self.warehouse.pick_type_id
        )
        ship_move = pick_move.move_dest_ids
        self.assertEqual(len(ship_move), 1)
        self.warehouse.delivery_pull = False
        self.warehouse.delivery_pull = True
        self._validate_picking(pick_move.picking_id)
        self._validate_picking(ship_move.picking_id)
        self.assertEqual(ship_move.state, "done")
        self.assertEqual(pick_move.move_dest_ids, ship_move)

    def test_enable_pull_preserves_pending_three_step_delivery(self):
        self.warehouse.delivery_steps = "pick_pack_ship"
        for pending_stage in ("pick", "pack"):
            with self.subTest(pending_stage=pending_stage):
                self.warehouse.delivery_pull = False
                pick = self._run_procurement(self.product, 3)
                self.assertEqual(len(pick), 1)
                pending = pick
                if pending_stage == "pack":
                    self._validate_picking(pick.picking_id)
                    pending = pick.move_dest_ids
                    self.assertEqual(len(pending), 1)
                    self.assertEqual(
                        pending.picking_type_id, self.warehouse.pack_type_id
                    )
                rules = self.warehouse.delivery_route_id.rule_ids
                with self.assertRaisesRegex(UserError, "Complete or cancel pending"):
                    self.warehouse.delivery_pull = True
                self.assertFalse(self.warehouse.delivery_pull)
                self.assertEqual(self.warehouse.delivery_route_id.rule_ids, rules)
                if pending_stage == "pick":
                    self._validate_picking(pick.picking_id)
                pack = pick.move_dest_ids
                self.assertEqual(len(pack), 1)
                self.assertEqual(pack.picking_type_id, self.warehouse.pack_type_id)
                self._validate_picking(pack.picking_id)
                ship = pack.move_dest_ids
                self.assertEqual(len(ship), 1)
                self.assertEqual(ship.picking_type_id, self.warehouse.out_type_id)
                self.assertEqual(ship.location_dest_id, self.customers_location)
                self._validate_picking(ship.picking_id)
                self.assertEqual((pick | pack | ship).mapped("state"), ["done"] * 3)
                self.warehouse.delivery_pull = True
                self.assertTrue(self.warehouse.delivery_pull)

    def test_pending_delivery_does_not_block_other_warehouse(self):
        self.warehouse.delivery_steps = "pick_ship"
        pick = self._run_procurement(self.product, 3)
        other = self.env["stock.warehouse"].create(
            {"name": "Other warehouse", "code": "OTH", "delivery_steps": "pick_ship"}
        )
        rules = self.warehouse.delivery_route_id.rule_ids
        other.delivery_pull = True
        self.assertTrue(other.delivery_pull)
        self.assertFalse(self.warehouse.delivery_pull)
        self.assertEqual(self.warehouse.delivery_route_id.rule_ids, rules)
        with self.assertRaisesRegex(UserError, "Complete or cancel pending"):
            self.warehouse.delivery_pull = True
        self._validate_picking(pick.picking_id)
        ship = pick.move_dest_ids
        self.assertEqual(len(ship), 1)
        self.assertEqual(ship.picking_type_id, self.warehouse.out_type_id)
        self._validate_picking(ship.picking_id)
        self.assertEqual(ship.state, "done")

    def test_pending_delivery_company_isolation(self):
        self.warehouse.delivery_steps = "pick_ship"
        pick = self._run_procurement(self.product, 3)
        company = self.env["res.company"].create({"name": "Other delivery company"})
        other = (
            self.env["stock.warehouse"]
            .with_company(company)
            .create(
                {
                    "name": "Other company warehouse",
                    "code": "OCW",
                    "company_id": company.id,
                    "delivery_steps": "pick_ship",
                }
            )
        )
        manager = new_test_user(
            self.env,
            login="other_company_inventory_manager",
            groups="stock.group_stock_manager",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        other.with_user(manager).with_context(
            allowed_company_ids=company.ids
        ).delivery_pull = True
        self.assertTrue(other.delivery_pull)
        with self.assertRaises(AccessError):
            self.warehouse.with_user(manager).with_context(
                allowed_company_ids=company.ids
            ).write({"delivery_pull": True})
        with self.assertRaisesRegex(UserError, "Complete or cancel pending"):
            self.warehouse.delivery_pull = True
        self.assertFalse(self.warehouse.delivery_pull)
        self._validate_picking(pick.picking_id)
        ship = pick.move_dest_ids
        self.assertEqual(len(ship), 1)
        self.assertEqual(ship.company_id, self.company)
        self._validate_picking(ship.picking_id)
        self.assertEqual(ship.state, "done")

    def test_enable_pull_preserves_pending_child_location_delivery(self):
        self.warehouse.delivery_steps = "pick_ship"
        child = self.env["stock.location"].create(
            {
                "name": "Output shelf",
                "location_id": self.warehouse.wh_output_stock_loc_id.id,
                "company_id": self.warehouse.company_id.id,
                "usage": "internal",
            }
        )
        for enable_pull in (False, True):
            with self.subTest(enable_pull=enable_pull):
                self.warehouse.delivery_pull = False
                pick_move = self._run_procurement(self.product, 3)
                self.assertEqual(len(pick_move), 1)
                pick_move.picking_id.location_dest_id = child
                self.assertEqual(pick_move.location_dest_id, child)
                self.assertFalse(pick_move.move_dest_ids)
                if enable_pull:
                    with self.assertRaisesRegex(
                        UserError, "Complete or cancel pending picking"
                    ):
                        self.warehouse.delivery_pull = True
                    self.assertFalse(self.warehouse.delivery_pull)
                self._validate_picking(pick_move.picking_id)
                ship_move = pick_move.move_dest_ids
                self.assertEqual(len(ship_move), 1)
                self.assertEqual(ship_move.location_id, child)
                self.assertEqual(ship_move.location_dest_id, self.customers_location)
                self._validate_picking(ship_move.picking_id)
                self.assertEqual(ship_move.state, "done")

    def test_enable_pull_after_cancelling_native_delivery(self):
        self.warehouse.delivery_steps = "pick_ship"
        moves = self._run_procurement(self.product, 3)
        moves._action_cancel()
        self.warehouse.delivery_pull = True
        self.assertTrue(self.warehouse.delivery_pull)
        self.assertEqual(moves.state, "cancel")

    def test_inventory_user_cannot_enable_pull_with_pending_delivery(self):
        self.warehouse.delivery_steps = "pick_ship"
        moves = self._run_procurement(self.product, 3)
        user = new_test_user(
            self.env, login="pull_inventory_user", groups="stock.group_stock_user"
        )
        with self.assertRaises(AccessError):
            self.warehouse.with_user(user).write({"delivery_pull": True})
        self.assertFalse(self.warehouse.delivery_pull)
        self.assertEqual(moves.state, "assigned")
        self.assertFalse(moves.move_dest_ids)

    def test_delivery_pick_pack_ship_with_pull_rules(self):
        """Test delivery pull rules with pick+pack+ship configuration."""
        # Configure warehouse with pick+ship and delivery pull rules
        self.warehouse.write(
            {"delivery_steps": "pick_pack_ship", "delivery_pull": True}
        )
        # Create chained delivery moves through a procurement
        moves = self._run_procurement(self.product, 10)
        # We get ship, pack and pick moves
        self.assertEqual(len(moves), 3)
        ship_move, pack_move, pick_move = moves
        self.assertEqual(ship_move.picking_type_id.code, "outgoing")
        self.assertEqual(ship_move.picking_type_id, self.warehouse.out_type_id)
        self.assertEqual(pack_move.picking_type_id.code, "internal")
        self.assertEqual(pack_move.picking_type_id, self.warehouse.pack_type_id)
        self.assertEqual(pick_move.picking_type_id.code, "internal")
        self.assertEqual(pick_move.picking_type_id, self.warehouse.pick_type_id)
        # All are chained
        self.assertEqual(ship_move.move_orig_ids, pack_move)
        self.assertEqual(pack_move.move_orig_ids, pick_move)
        self.assertEqual(pick_move.move_dest_ids, pack_move)
        self.assertEqual(pack_move.move_dest_ids, ship_move)
        self.assertEqual(pick_move.state, "assigned")
        self.assertEqual(pack_move.state, "waiting")
        self.assertEqual(ship_move.state, "waiting")
        # Validating the first move makes the next one available
        self._validate_picking(pick_move.picking_id)
        self.assertEqual(pick_move.state, "done")
        self.assertEqual(pack_move.state, "assigned")
        self.assertEqual(ship_move.state, "waiting")
        self._validate_picking(pack_move.picking_id)
        self.assertEqual(pack_move.state, "done")
        self.assertEqual(ship_move.state, "assigned")
        self._validate_picking(ship_move.picking_id)
        self.assertEqual(ship_move.state, "done")

    def test_delivery_multi_steps_toggle_delivery_pull(self):
        """First enable multi-steps delivery route, then enable delivery pull rules.

        Delivery route configuration should be updated accordingly.
        """
        # Configure warehouse with pick+ship at first...
        self.warehouse.delivery_steps = "pick_ship"
        # ...then enable delivery pull rules
        self.warehouse.delivery_pull = True
        # Create chained delivery moves through a procurement
        moves = self._run_procurement(self.product, 10)
        # We get ship and pick moves
        self.assertEqual(len(moves), 2)
        ship_move, pick_move = moves
        self.assertEqual(ship_move.picking_type_id.code, "outgoing")
        self.assertEqual(ship_move.picking_type_id, self.warehouse.out_type_id)
        self.assertEqual(pick_move.picking_type_id.code, "internal")
        self.assertEqual(pick_move.picking_type_id, self.warehouse.pick_type_id)
        # Both are chained
        self.assertEqual(ship_move.move_orig_ids, pick_move)
        self.assertEqual(pick_move.move_dest_ids, ship_move)
        self.assertEqual(pick_move.state, "assigned")
        self.assertEqual(ship_move.state, "waiting")
        # Validating the first move makes the next one available
        self._validate_picking(pick_move.picking_id)
        self.assertEqual(pick_move.state, "done")
        self.assertEqual(ship_move.state, "assigned")
        self._validate_picking(ship_move.picking_id)
        self.assertEqual(ship_move.state, "done")
