# Copyright 2025 ForgeFlow S.L. (http://www.forgeflow.com)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl)

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestWarehouseResupplyRoutePush(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wh_0 = cls.env.ref("stock.warehouse0")
        cls.company_2 = cls.env["res.company"].create({"name": "Test company 2"})
        cls.partner_wh1 = cls.env["res.partner"].create({"name": "WH1"})
        cls.partner_wh2 = cls.env["res.partner"].create({"name": "WH2"})
        cls.partner_wh5 = cls.env["res.partner"].create({"name": "WH5"})
        cls.wh_comp_2 = cls.env["stock.warehouse"].create(
            {
                "name": "Test WH company 2",
                "code": "WHC2",
                "company_id": cls.company_2.id,
            }
        )
        cls.wh_1 = cls.env["stock.warehouse"].create(
            {"name": "Test WH 1", "code": "WH1", "partner_id": cls.partner_wh1.id}
        )
        cls.wh_2 = cls.env["stock.warehouse"].create(
            {
                "name": "Test WH 2",
                "code": "WH2",
                "partner_id": cls.partner_wh2.id,
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, [cls.wh_1.id])],
            }
        )
        cls.wh_5 = cls.env["stock.warehouse"].create(
            {
                "name": "Test WH 5",
                "code": "WH5",
                "partner_id": cls.partner_wh5.id,
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, [cls.wh_1.id])],
            }
        )
        cls.route_wh_1_to_wh_2 = cls.wh_2.resupply_route_ids
        cls.route_wh_1_to_wh_5 = cls.wh_5.resupply_route_ids
        cls.product = cls.env["product.product"].create(
            {
                "name": "Test product",
                "is_storable": True,
                "route_ids": [
                    (6, 0, [cls.route_wh_1_to_wh_2.id, cls.route_wh_1_to_wh_5.id])
                ],
            }
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product,
            cls.wh_1.lot_stock_id,
            10,
        )
        cls.category = cls.env["product.category"].create({"name": "Test Category"})
        cls.product_2 = cls.env["product.product"].create(
            {
                "name": "Test product 2",
                "is_storable": True,
                "categ_id": cls.category.id,
            }
        )

    def _run_procurement(self, product, wh, qty):
        moves_before = self.env["stock.move"].search([])
        rules = self.env["stock.rule"]
        uom = product.uom_id
        proc_qty, proc_uom = uom._adjust_uom_quantities(qty, uom)
        today = fields.Date.today()
        values = {
            "date_planned": today,
            "date_deadline": today,
            "warehouse_id": wh or False,
            "company_id": self.company,
        }
        procurement = rules.Procurement(
            product,
            proc_qty,
            proc_uom,
            wh.lot_stock_id,
            product.name,
            "procure test",
            self.company,
            values,
        )
        rules.run([procurement])
        moves_after = self.env["stock.move"].search([])
        return moves_after - moves_before

    def _validate_picking(self, picking):
        picking.move_line_ids.write({"picked": True})
        picking._action_done()

    def test_warehouse_rename_updates_inter_warehouse_sequences(self):
        manager = new_test_user(
            self.env,
            login="resupply_rename_manager",
            groups="stock.group_stock_manager",
            context={"no_reset_password": True},
        )
        self.wh_1.with_user(manager).write({"name": "Renamed supplier", "code": "NEW"})
        for picking_type, suffix in (
            (self.wh_1.out_inter_wh_internal_type_id, "IW"),
            (self.wh_1.out_inter_wh_external_type_id, "IWE"),
        ):
            with self.subTest(operation=suffix):
                self.assertEqual(picking_type.sequence_id.prefix, f"NEW/{suffix}/")
                self.assertIn("Renamed supplier", picking_type.sequence_id.name)
                picking = self.env["stock.picking"].create(
                    {"picking_type_id": picking_type.id}
                )
                self.assertTrue(picking.name.startswith(f"NEW/{suffix}/"))

    def test_shared_default_address_is_rejected(self):
        warehouses = self.env["stock.warehouse"]
        first = warehouses.create(
            {
                "name": "Shared address receiver A",
                "code": "SHRA",
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        self.assertEqual(first.partner_id, self.company.partner_id)
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                warehouses.create(
                    {
                        "name": "Shared address receiver B",
                        "code": "SHRB",
                        "resupply_wh_push": True,
                        "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
                    }
                )

    def test_shared_address_change_keeps_existing_routes(self):
        old_routes = self.wh_5.resupply_route_ids
        old_names = old_routes.mapped("name")
        old_partner = self.wh_5.partner_id
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                self.wh_5.partner_id = self.wh_2.partner_id
        self.assertEqual(self.wh_5.partner_id, old_partner)
        self.assertEqual(self.wh_5.resupply_route_ids, old_routes)
        self.assertTrue(all(old_routes.mapped("active")))
        self.assertTrue(all(old_routes.rule_ids.mapped("active")))
        self.assertEqual(old_routes.mapped("name"), old_names)

    def test_existing_shared_address_regeneration_keeps_routes(self):
        old_routes = self.wh_5.resupply_route_ids
        old_names = old_routes.mapped("name")
        # Reproduce a conflicting configuration already present in an older database.
        self.wh_5.flush_recordset(["partner_id"])
        self.env.cr.execute(
            "UPDATE stock_warehouse SET partner_id = %s WHERE id = %s",
            (self.wh_2.partner_id.id, self.wh_5.id),
        )
        self.wh_5.invalidate_recordset(["partner_id"])
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                self.wh_5.action_recreate_resupply_routes()
        self.assertEqual(self.wh_5.resupply_route_ids, old_routes)
        self.assertTrue(all(old_routes.mapped("active")))
        self.assertTrue(all(old_routes.rule_ids.mapped("active")))
        self.assertEqual(old_routes.mapped("name"), old_names)

    def test_shared_address_route_reactivation_is_rejected(self):
        old_route = self.wh_2.resupply_route_ids
        self.wh_2.resupply_wh_ids = [(6, 0, [])]
        self.assertFalse(old_route.active)
        other = self.env["stock.warehouse"].create(
            {
                "name": "Reactivation address receiver",
                "code": "RAWH",
                "partner_id": self.wh_2.partner_id.id,
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                self.wh_2.resupply_wh_ids = [(6, 0, self.wh_1.ids)]
        self.assertFalse(old_route.active)
        self.assertFalse(self.wh_2.resupply_wh_ids)
        self.assertTrue(other.resupply_route_ids.active)

    def test_disabled_push_rule_is_ignored_with_inactive_context(self):
        disabled = self.wh_2.resupply_route_ids.rule_ids.filtered(
            lambda rule: rule.action == "push"
        )
        disabled.active = False
        other = (
            self.env["stock.warehouse"]
            .with_context(active_test=False)
            .create(
                {
                    "name": "Disabled rule address receiver",
                    "code": "DIWH",
                    "partner_id": self.wh_2.partner_id.id,
                    "resupply_wh_push": True,
                    "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
                }
            )
        )
        self.assertTrue(other.resupply_route_ids.active)
        self.assertTrue(
            other.resupply_route_ids.rule_ids.filtered(
                lambda rule: rule.action == "push"
            ).active
        )

    def test_shared_address_with_pull_route_is_allowed(self):
        warehouses = self.env["stock.warehouse"]
        pull_receiver = warehouses.create(
            {
                "name": "Shared address pull receiver",
                "code": "SHPUL",
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        push_receiver = warehouses.create(
            {
                "name": "Shared address push receiver",
                "code": "SHPUS",
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        self.assertEqual(pull_receiver.partner_id, push_receiver.partner_id)
        self.assertNotIn(
            "push", pull_receiver.resupply_route_ids.rule_ids.mapped("action")
        )
        self.assertIn(
            "push", push_receiver.resupply_route_ids.rule_ids.mapped("action")
        )

    def test_address_change_waits_for_pending_push_delivery(self):
        delivery = self._run_procurement(self.product, self.wh_2, 5)
        old_partner = self.wh_2.partner_id
        new_partner = self.env["res.partner"].create({"name": "New WH2 address"})
        self.assertEqual(delivery.picking_id.partner_id, old_partner)
        # A different receiver uses the same supplier and transit location.
        self.wh_5.partner_id = self.env["res.partner"].create(
            {"name": "New WH5 address"}
        )
        self.wh_2.partner_id = old_partner
        with self.assertRaisesRegex(ValidationError, "pending"), self.cr.savepoint():
            self.wh_2.partner_id = new_partner
        self.assertEqual(self.wh_2.partner_id, old_partner)
        self._validate_picking(delivery.picking_id)
        self.assertEqual(
            delivery.move_dest_ids.location_dest_id, self.wh_2.lot_stock_id
        )
        self.wh_2.partner_id = new_partner
        self.wh_5.partner_id = old_partner
        self.assertEqual(delivery.move_dest_ids.picking_type_id, self.wh_2.in_type_id)

    def _create_pending_transit_move(self, product=None):
        transit = self.wh_2._get_transit_locations()[0]
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.wh_1.out_inter_wh_internal_type_id.id,
                "location_id": self.wh_1.lot_stock_id.id,
                "location_dest_id": transit.id,
                "partner_id": self.wh_2.partner_id.id,
            }
        )
        product = product or self.product
        return self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": product.id,
                "product_uom": product.uom_id.id,
                "product_uom_qty": 5,
                "location_id": self.wh_1.lot_stock_id.id,
                "location_dest_id": transit.id,
            }
        )

    def test_address_change_waits_for_manual_push_delivery(self):
        move = self._create_pending_transit_move()
        manager = new_test_user(
            self.env,
            login="resupply_address_manager",
            groups="stock.group_stock_manager",
            context={"no_reset_password": True},
        )
        partner = self.env["res.partner"].create({"name": "New manual receipt address"})
        with self.assertRaisesRegex(ValidationError, "pending"), self.cr.savepoint():
            self.wh_2.with_user(manager).partner_id = partner
        move.picking_id.action_cancel()
        self.wh_2.with_user(manager).partner_id = partner

    def _check_address_change_with_inactive_pending_delivery(self, inactive_kind):
        delivery = self._run_procurement(self.product, self.wh_2, 5)
        route = self.wh_2.resupply_route_ids
        push_rule = route.rule_ids.filtered(lambda rule: rule.action == "push")
        target = {
            "warehouse": self.wh_2,
            "route": route,
            "rule": push_rule,
        }[inactive_kind]
        old_partner = self.wh_2.partner_id
        partner = self.env["res.partner"].create({"name": "New inactive address"})
        target.active = False
        self.assertFalse(self.wh_2._get_active_push_resupply_rules())
        with self.assertRaisesRegex(ValidationError, "pending"), self.cr.savepoint():
            self.wh_2.partner_id = partner
        self.assertEqual(self.wh_2.partner_id, old_partner)
        self.assertFalse(target.active)
        target.active = True
        self._validate_picking(delivery.picking_id)
        self.assertEqual(
            delivery.move_dest_ids.location_dest_id, self.wh_2.lot_stock_id
        )
        self.wh_2.partner_id = partner

    def test_address_change_waits_for_archived_receiver_delivery(self):
        self._check_address_change_with_inactive_pending_delivery("warehouse")

    def test_address_change_waits_for_archived_route_delivery(self):
        self._check_address_change_with_inactive_pending_delivery("route")

    def test_address_change_waits_for_archived_rule_delivery(self):
        self._check_address_change_with_inactive_pending_delivery("rule")

    def test_address_change_ignores_inactive_unrelated_transfers(self):
        move = self._create_pending_transit_move(self.product_2)
        self.wh_2.active = False
        partner = self.env["res.partner"].create({"name": "New inactive address"})
        self.wh_2.partner_id = partner
        self.wh_2.active = True
        self.assertNotEqual(move.partner_id, partner)

    def test_address_change_ignores_inactive_existing_receipt_chain(self):
        move = self._create_pending_transit_move()
        receipt = self.env["stock.move"].create(
            {
                "product_id": self.product.id,
                "product_uom": self.product.uom_id.id,
                "product_uom_qty": 5,
                "location_id": move.location_dest_id.id,
                "location_dest_id": self.wh_2.lot_stock_id.id,
                "picking_type_id": self.wh_2.in_type_id.id,
                "move_orig_ids": [(4, move.id)],
            }
        )
        route = self.wh_2.resupply_route_ids
        route.active = False
        self.wh_2.partner_id = self.env["res.partner"].create(
            {"name": "New inactive linked receipt address"}
        )
        route.active = True
        self.assertEqual(move.move_dest_ids, receipt)

    def test_unrelated_archived_rule_cannot_hide_pending_delivery(self):
        self._run_procurement(self.product, self.wh_2, 5)
        other_route = self.wh_5.resupply_route_ids
        other_rule = other_route.rule_ids.filtered(lambda rule: rule.action == "push")
        other_route.sequence = 0
        other_route.active = False
        other_rule.push_domain = False
        partner = self.env["res.partner"].create({"name": "New pending address"})
        with self.assertRaisesRegex(ValidationError, "pending"), self.cr.savepoint():
            self.wh_2.partner_id = partner

    def test_address_change_ignores_unrelated_transfers(self):
        move = self._create_pending_transit_move(self.product_2)
        partner = self.env["res.partner"].create({"name": "New unrelated address"})
        self.wh_2.partner_id = partner
        self.assertNotEqual(move.partner_id, partner)

    def test_address_change_ignores_existing_receipt_chain(self):
        move = self._create_pending_transit_move()
        receipt = self.env["stock.move"].create(
            {
                "product_id": self.product.id,
                "product_uom": self.product.uom_id.id,
                "product_uom_qty": 5,
                "location_id": move.location_dest_id.id,
                "location_dest_id": self.wh_2.lot_stock_id.id,
                "picking_type_id": self.wh_2.in_type_id.id,
                "move_orig_ids": [(4, move.id)],
            }
        )
        self.assertTrue(move._skip_push())
        self.wh_2.partner_id = self.env["res.partner"].create(
            {"name": "New already linked receipt address"}
        )
        self.assertEqual(move.move_dest_ids, receipt)

    def test_inventory_user_cannot_change_push_receiver_address(self):
        user = new_test_user(
            self.env,
            login="resupply_address_user",
            groups="stock.group_stock_user",
            context={"no_reset_password": True},
        )
        old = self.wh_2.partner_id
        partner = self.env["res.partner"].create({"name": "Unauthorized new address"})
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.wh_2.with_user(user).partner_id = partner
        self.assertEqual(self.wh_2.partner_id, old)

    def test_new_address_updates_rules_and_manual_receipt(self):
        new_partner = self.env["res.partner"].create({"name": "New receiving address"})
        self.wh_2.partner_id = new_partner
        push_rule = self.wh_2.resupply_route_ids.rule_ids.filtered(
            lambda rule: rule.action == "push"
        )
        transit = push_rule.location_src_id
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.wh_1.out_inter_wh_internal_type_id.id,
                "location_id": self.wh_1.lot_stock_id.id,
                "location_dest_id": transit.id,
                "partner_id": new_partner.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom": self.product.uom_id.id,
                            "product_uom_qty": 5,
                            "location_id": self.wh_1.lot_stock_id.id,
                            "location_dest_id": transit.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        self._validate_picking(picking)
        receipt = picking.move_ids.move_dest_ids
        self.assertEqual(len(receipt), 1)
        self.assertEqual(receipt.location_dest_id, self.wh_2.lot_stock_id)
        self.assertEqual(receipt.picking_type_id, self.wh_2.in_type_id)
        outgoing_rule = self.wh_2.resupply_route_ids.rule_ids.filtered(
            lambda rule: rule.action == "pull"
            and rule.picking_type_id.code == "outgoing"
        )
        self.assertEqual(outgoing_rule.partner_address_id, new_partner)

    def test_restored_route_uses_current_address(self):
        route = self.wh_2.resupply_route_ids
        self.wh_2.resupply_wh_ids = [(6, 0, [])]
        new_partner = self.env["res.partner"].create(
            {"name": "Restored receiving address"}
        )
        self.wh_2.partner_id = new_partner
        self.wh_2.resupply_wh_ids = [(6, 0, self.wh_1.ids)]
        self.assertEqual(self.wh_2.resupply_route_ids, route)
        self.assertTrue(route.active)
        push_rule = route.rule_ids.filtered(lambda rule: rule.action == "push")
        self.assertEqual(
            push_rule.push_domain,
            f"[('partner_id', '=', {new_partner.id})]",
        )
        outgoing_rule = route.rule_ids.filtered(
            lambda rule: rule.action == "pull"
            and rule.picking_type_id.code == "outgoing"
        )
        self.assertEqual(outgoing_rule.partner_address_id, new_partner)

    def test_push_receiver_address_cannot_be_cleared(self):
        old_partner = self.wh_2.partner_id
        with self.assertRaisesRegex(ValidationError, "Address is required"):
            with self.cr.savepoint():
                self.wh_2.partner_id = False
        self.assertEqual(self.wh_2.partner_id, old_partner)

    def test_direct_route_restore_rejects_shared_address(self):
        old_route = self.wh_2.resupply_route_ids
        old_route.action_archive()
        self.env["stock.warehouse"].create(
            {
                "name": "Direct route restore receiver",
                "code": "DRWH",
                "partner_id": self.wh_2.partner_id.id,
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                old_route.action_unarchive()
        self.assertFalse(old_route.active)

    def test_direct_rule_restore_rejects_shared_address(self):
        old_rule = self.wh_2.resupply_route_ids.rule_ids.filtered(
            lambda rule: rule.action == "push"
        )
        old_rule.active = False
        self.env["stock.warehouse"].create(
            {
                "name": "Direct rule restore receiver",
                "code": "DSWH",
                "partner_id": self.wh_2.partner_id.id,
                "resupply_wh_push": True,
                "resupply_wh_ids": [(6, 0, self.wh_1.ids)],
            }
        )
        with self.assertRaisesRegex(ValidationError, "same address"):
            with self.cr.savepoint():
                old_rule.active = True
        self.assertFalse(old_rule.active)

    def test_direct_route_restore_updates_changed_address(self):
        route = self.wh_2.resupply_route_ids
        route.action_archive()
        partner = self.env["res.partner"].create({"name": "New route restore address"})
        self.wh_2.partner_id = partner
        route.action_unarchive()
        self.assertEqual(
            route.rule_ids.filtered(lambda rule: rule.action == "push").push_domain,
            f"[('partner_id', '=', {partner.id})]",
        )
        self.assertEqual(
            route.rule_ids.filtered(
                lambda rule: rule.action == "pull"
                and rule.picking_type_id.code == "outgoing"
            ).partner_address_id,
            partner,
        )

    def test_direct_rule_restore_updates_changed_address(self):
        route = self.wh_2.resupply_route_ids
        rule = route.rule_ids.filtered(lambda rule: rule.action == "push")
        rule.active = False
        partner = self.env["res.partner"].create({"name": "New rule restore address"})
        self.wh_2.partner_id = partner
        rule.active = True
        self.assertEqual(rule.push_domain, f"[('partner_id', '=', {partner.id})]")
        self.assertEqual(
            route.rule_ids.filtered(
                lambda item: item.action == "pull"
                and item.picking_type_id.code == "outgoing"
            ).partner_address_id,
            partner,
        )

    def test_archived_receiver_does_not_receive_manual_delivery(self):
        route = self.wh_2.resupply_route_ids
        push_rule = route.rule_ids.filtered(lambda rule: rule.action == "push")
        transit = push_rule.location_src_id
        self.wh_2.active = False
        self.assertFalse(route.active)
        self.assertFalse(push_rule.active)
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.wh_1.out_inter_wh_internal_type_id.id,
                "location_id": self.wh_1.lot_stock_id.id,
                "location_dest_id": transit.id,
                "partner_id": self.wh_2.partner_id.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom": self.product.uom_id.id,
                            "product_uom_qty": 5,
                            "location_id": self.wh_1.lot_stock_id.id,
                            "location_dest_id": transit.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        self._validate_picking(picking)
        self.assertFalse(picking.move_ids.move_dest_ids)

    def test_restoring_warehouse_preserves_deprecated_routes(self):
        deprecated_route = self.wh_2.resupply_route_ids
        deprecated_route.warehouse_ids = self.wh_2
        deprecated_rules = deprecated_route.rule_ids
        self.wh_2.action_recreate_resupply_routes()
        current_route = self.wh_2.resupply_route_ids
        self.assertFalse(deprecated_route.active)
        self.assertIn(current_route, self.product.route_ids)
        self.wh_2.active = False
        self.assertFalse(current_route.active)
        partner = self.env["res.partner"].create({"name": "Warehouse restore address"})
        self.wh_2.partner_id = partner
        self.wh_2.active = True
        self.assertTrue(current_route.active)
        self.assertFalse(deprecated_route.active)
        self.assertFalse(deprecated_rules.filtered("active"))
        self.assertIn(self.wh_2, deprecated_route.warehouse_ids)
        self.assertIn(self.wh_2, current_route.warehouse_ids)
        self.assertIn(current_route, self.product.route_ids)
        push_rule = current_route.rule_ids.filtered(lambda rule: rule.action == "push")
        self.assertEqual(push_rule.push_domain, f"[('partner_id', '=', {partner.id})]")
        moves = self._run_procurement(self.product, self.wh_2, 5)
        self._validate_picking(moves.picking_id)
        self.assertEqual(moves.move_dest_ids.location_dest_id, self.wh_2.lot_stock_id)

    def test_restore_with_removed_connection_and_no_address(self):
        route = self.wh_2.resupply_route_ids
        route.warehouse_ids = self.wh_2
        rules = route.rule_ids
        self.wh_2.active = False
        self.assertTrue(route.archived_with_warehouse)
        self.wh_2.write({"resupply_wh_ids": [(5, 0, 0)], "partner_id": False})
        self.wh_2.active = True
        self.assertTrue(self.wh_2.active)
        self.assertFalse(route.active)
        self.assertFalse(route.archived_with_warehouse)
        self.assertFalse(rules.filtered("active"))
        self.assertIn(self.wh_2, route.warehouse_ids)

    def test_restore_keeps_deprecated_route_without_address_archived(self):
        deprecated = self.wh_2.resupply_route_ids
        deprecated.warehouse_ids = self.wh_2
        old_rules = deprecated.rule_ids
        self.wh_2.action_recreate_resupply_routes()
        current = self.wh_2.resupply_route_ids
        current_rules = current.rule_ids
        self.wh_2.active = False
        self.wh_2.write({"resupply_wh_ids": [(5, 0, 0)], "partner_id": False})
        self.wh_2.active = True
        self.assertFalse(deprecated.active)
        self.assertFalse(current.active)
        self.assertFalse(old_rules.filtered("active"))
        self.assertFalse(current_rules.filtered("active"))
        self.assertFalse(current.archived_with_warehouse)
        self.assertIn(self.wh_2, deprecated.warehouse_ids)

    def test_restore_keeps_unassigned_deprecated_rules_archived(self):
        deprecated = self.wh_2.resupply_route_ids
        self.assertFalse(deprecated.warehouse_ids)
        rules = deprecated.rule_ids
        self.wh_2.action_recreate_resupply_routes()
        current = self.wh_2.resupply_route_ids
        self.wh_2.active = False
        self.wh_2.active = True
        self.assertTrue(current.active)
        self.assertFalse(deprecated.active)
        self.assertFalse(rules.filtered("active"))

    def test_restore_keeps_manually_archived_route_disabled(self):
        route = self.wh_2.resupply_route_ids
        route.warehouse_ids = self.wh_2
        rules = route.rule_ids
        route.action_archive()
        self.assertFalse(route.archived_with_warehouse)
        self.wh_2.active = False
        self.wh_2.active = True
        self.assertFalse(route.active)
        self.assertFalse(rules.filtered("active"))
        self.assertFalse(route.archived_with_warehouse)
        self.assertIn(self.wh_2, route.warehouse_ids)

    def test_batch_restore_preserves_deprecated_routes(self):
        warehouses = self.wh_2 | self.wh_5
        deprecated = warehouses.resupply_route_ids
        for warehouse in warehouses:
            warehouse.resupply_route_ids.warehouse_ids = warehouse
        rules = deprecated.rule_ids
        warehouses.action_recreate_resupply_routes()
        current = warehouses.resupply_route_ids
        warehouses.active = False
        warehouses.active = True
        self.assertTrue(all(current.mapped("active")))
        self.assertFalse(deprecated.filtered("active"))
        self.assertFalse(rules.filtered("active"))
        self.assertTrue(all(warehouses.mapped("active")))
        self.assertTrue(current <= self.product.route_ids)

    def test_inventory_manager_restore_preserves_deprecated_routes(self):
        manager = new_test_user(
            self.env,
            login="resupply_restore_deprecated_manager",
            groups="stock.group_stock_manager",
            context={"no_reset_password": True},
        )
        warehouse = self.wh_2.with_user(manager)
        deprecated = warehouse.resupply_route_ids
        deprecated.warehouse_ids = warehouse
        rules = deprecated.rule_ids
        warehouse.action_recreate_resupply_routes()
        current = warehouse.resupply_route_ids
        warehouse.active = False
        warehouse.active = True
        self.assertTrue(current.active)
        self.assertFalse(deprecated.active)
        self.assertFalse(rules.filtered("active"))
        self.assertIn(warehouse, deprecated.warehouse_ids)

    def test_push_rule_cannot_be_restored_for_archived_warehouse(self):
        route = self.wh_2.resupply_route_ids
        push_rule = route.rule_ids.filtered(lambda rule: rule.action == "push")
        self.wh_2.active = False
        route.action_unarchive()
        self.assertFalse(push_rule.active)
        with self.assertRaisesRegex(ValidationError, "Restore warehouse"):
            with self.cr.savepoint():
                push_rule.active = True
        self.assertFalse(push_rule.active)

    def test_inventory_manager_can_archive_and_restore_push_receiver(self):
        manager = new_test_user(
            self.env,
            login="resupply_archive_manager",
            groups="stock.group_stock_manager",
            context={"no_reset_password": True},
        )
        warehouse = self.wh_2.with_user(manager)
        self.assertFalse(warehouse.env.su)
        route = warehouse.resupply_route_ids
        warehouse.active = False
        self.assertFalse(route.active)
        self.assertTrue(route.archived_with_warehouse)
        warehouse.active = True
        self.assertTrue(route.active)
        self.assertFalse(route.archived_with_warehouse)

    def test_inventory_user_cannot_archive_push_receiver(self):
        user = new_test_user(
            self.env,
            login="resupply_archive_user",
            groups="stock.group_stock_user",
            context={"no_reset_password": True},
        )
        warehouse = self.wh_2.with_user(user)
        self.assertFalse(warehouse.env.su)
        route = self.wh_2.resupply_route_ids
        with self.assertRaises(AccessError):
            with self.cr.savepoint():
                warehouse.active = False
        self.assertTrue(self.wh_2.active)
        self.assertTrue(route.active)
        self.assertFalse(route.archived_with_warehouse)

    def test_01_resupply_from_wh_push(self):
        """Test inter-warehouse with push option enabled."""
        moves = self._run_procurement(self.product, self.wh_2, 10)
        # We expect only the delivery from wh 1 to wh 2.
        self.assertEqual(len(moves), 1)
        delivery_from_wh_1 = moves
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(
            delivery_from_wh_1.picking_type_id, self.wh_1.out_inter_wh_internal_type_id
        )
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first move create the next one
        self._validate_picking(delivery_from_wh_1.picking_id)
        self.assertEqual(delivery_from_wh_1.state, "done")
        receipt_at_wh_2 = delivery_from_wh_1.move_dest_ids
        self.assertEqual(len(receipt_at_wh_2), 1)
        self.assertEqual(receipt_at_wh_2.state, "assigned")
        self.assertEqual(receipt_at_wh_2.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_2.location_id
        )
        self._validate_picking(receipt_at_wh_2.picking_id)
        self.assertEqual(receipt_at_wh_2.state, "done")

    def test_02_resupply_from_wh_pull(self):
        """Test inter-warehouse with pull option, standard behavior."""
        # Disable push option and recreate routes.
        self.wh_2.write({"resupply_wh_push": False})
        self.wh_2.action_recreate_resupply_routes()
        self.assertFalse(self.route_wh_1_to_wh_2.active)
        new_resupply_route = self.wh_2.resupply_route_ids
        self.assertTrue(new_resupply_route.active)
        moves = self._run_procurement(self.product, self.wh_2, 10)
        # We expect both the delivery from wh 1 and the receipt at wh 2.
        self.assertEqual(len(moves), 2)
        receipt_at_wh_2, delivery_from_wh_1 = moves
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(delivery_from_wh_1.picking_type_id, self.wh_1.out_type_id)
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first move to process second one.
        self.assertEqual(receipt_at_wh_2.state, "waiting")
        self._validate_picking(delivery_from_wh_1.picking_id)
        self.assertEqual(delivery_from_wh_1.state, "done")
        self.assertEqual(receipt_at_wh_2.state, "assigned")
        self.assertEqual(receipt_at_wh_2.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_2.location_id
        )
        self._validate_picking(receipt_at_wh_2.picking_id)
        self.assertEqual(receipt_at_wh_2.state, "done")

    def test_03_resupply_from_wh_push_and_3_steps(self):
        """Test inter-warehouse with 3 steps delivery in the source wh and push
        option enabled for inter-warehouse."""
        # Enable 3 steps in wh 1 and recreate routes in wh 2.
        # In inter-warehouse it doesn't matter 2 or 3 steps, it will always be a
        # 2-step delivery from the supplier warehouse. This is standard Odoo behavior.
        self.wh_1.write(
            {
                "delivery_steps": "pick_pack_ship",
            }
        )
        # Note that this manual recreation is needed and does not even happen in
        # standard Odoo with standard routes.
        self.wh_2.action_recreate_resupply_routes()
        self.assertFalse(self.route_wh_1_to_wh_2.active)
        new_resupply_route = self.wh_2.resupply_route_ids
        self.assertTrue(new_resupply_route.active)
        moves = self._run_procurement(self.product, self.wh_2, 10)
        # As mentioned above, we expect the pick operation and the delivery from wh 1.
        self.assertEqual(len(moves), 2)
        delivery_from_wh_1, pick_in_wh_1 = moves
        self.assertEqual(pick_in_wh_1.picking_type_id.code, "internal")
        self.assertEqual(pick_in_wh_1.location_id, self.wh_1.lot_stock_id)
        self.assertEqual(
            pick_in_wh_1.location_dest_id, self.wh_1.wh_output_stock_loc_id
        )
        self.assertEqual(delivery_from_wh_1.state, "waiting")
        self.assertEqual(pick_in_wh_1.move_dest_ids, delivery_from_wh_1)
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(
            delivery_from_wh_1.picking_type_id, self.wh_1.out_inter_wh_internal_type_id
        )
        self.assertEqual(
            delivery_from_wh_1.location_id, self.wh_1.wh_output_stock_loc_id
        )
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first 2 steps will generate the receipt at the supplied wh.
        self._validate_picking(pick_in_wh_1.picking_id)
        self.assertEqual(pick_in_wh_1.state, "done")
        self.assertEqual(delivery_from_wh_1.state, "assigned")
        self._validate_picking(delivery_from_wh_1.picking_id)
        self.assertEqual(delivery_from_wh_1.state, "done")
        receipt_at_wh_2 = delivery_from_wh_1.move_dest_ids
        self.assertEqual(len(receipt_at_wh_2), 1)
        self.assertEqual(receipt_at_wh_2.state, "assigned")
        self.assertEqual(receipt_at_wh_2.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_2.location_id
        )
        self._validate_picking(receipt_at_wh_2.picking_id)
        self.assertEqual(receipt_at_wh_2.state, "done")

    def test_04_resupply_from_wh_pull_and_3_steps(self):
        """Test inter-warehouse with 3 steps delivery in the source wh and pull
        option enabled for inter-warehouse, standard behavior."""
        # Disable push option and recreate routes.
        self.wh_2.write({"resupply_wh_push": False})
        # In inter-warehouse it doesn't matter 2 or 3 steps, it will always be a
        # 2-step delivery from the supplier warehouse. This is standard Odoo behavior.
        self.wh_1.write(
            {
                "delivery_steps": "pick_pack_ship",
            }
        )
        # Note that this manual recreation is needed and does not even happen in
        # standard Odoo with standard routes.
        self.wh_2.action_recreate_resupply_routes()
        self.assertFalse(self.route_wh_1_to_wh_2.active)
        new_resupply_route = self.wh_2.resupply_route_ids
        self.assertTrue(new_resupply_route.active)
        moves = self._run_procurement(self.product, self.wh_2, 10)
        # As mentioned above, we expect the pick operation and the delivery
        # from wh 1 and the receipt at wh 2.
        self.assertEqual(len(moves), 3)
        receipt_at_wh_2, delivery_from_wh_1, pick_in_wh_1 = moves
        self.assertEqual(pick_in_wh_1.picking_type_id.code, "internal")
        self.assertEqual(pick_in_wh_1.location_id, self.wh_1.lot_stock_id)
        # This is sending first to pack location and not to output. It
        # doesn't make sense, but it is the standard Odoo behavior...
        self.assertEqual(pick_in_wh_1.location_dest_id, self.wh_1.wh_pack_stock_loc_id)
        self.assertEqual(delivery_from_wh_1.state, "waiting")
        self.assertEqual(pick_in_wh_1.move_dest_ids, delivery_from_wh_1)
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(delivery_from_wh_1.picking_type_id, self.wh_1.out_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_id, self.wh_1.wh_output_stock_loc_id
        )
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first move to process second one.
        self.assertEqual(delivery_from_wh_1.move_dest_ids, receipt_at_wh_2)
        self.assertEqual(receipt_at_wh_2.state, "waiting")
        self.assertEqual(receipt_at_wh_2.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_2.location_id
        )

    def test_05_recreate_routes_assignation(self):
        """Test that the resupply routes are correctly assigned after
        recreating new ones."""
        wh_3 = self.env["stock.warehouse"].create({"name": "Test WH 3", "code": "WH3"})
        wh_4 = self.env["stock.warehouse"].create(
            {
                "name": "Test WH 4",
                "code": "WH4",
                "resupply_wh_ids": [(6, 0, [self.wh_1.id, self.wh_2.id, wh_3.id])],
            }
        )

        wh_4_old_routes = wh_4.resupply_route_ids
        self.assertEqual(len(wh_4_old_routes), 3)
        r_wh_1_to_wh4 = wh_4_old_routes.filtered(lambda r: "WH 1" in r.name)
        self.assertEqual(len(r_wh_1_to_wh4), 1)
        r_wh_2_to_wh4 = wh_4_old_routes.filtered(lambda r: "WH 2" in r.name)
        self.assertEqual(len(r_wh_2_to_wh4), 1)
        r_wh_3_to_wh4 = wh_4_old_routes.filtered(lambda r: "WH 3" in r.name)
        self.assertEqual(len(r_wh_3_to_wh4), 1)
        # Assign one route for a product, a product category and a warehouse.
        self.product.route_ids += r_wh_1_to_wh4
        self.category.route_ids = r_wh_2_to_wh4
        wh_4.route_ids += r_wh_3_to_wh4
        # Change to push and recreate routes:
        wh_4.write({"resupply_wh_push": True})
        wh_4.action_recreate_resupply_routes()
        self.assertTrue(all(not r.active for r in wh_4_old_routes))
        new_resupply_route = wh_4.resupply_route_ids
        self.assertEqual(len(new_resupply_route), 3)
        new_wh_1_to_wh4 = new_resupply_route.filtered(lambda r: "WH 1" in r.name)
        self.assertEqual(len(new_wh_1_to_wh4), 1)
        new_wh_2_to_wh4 = new_resupply_route.filtered(lambda r: "WH 2" in r.name)
        self.assertEqual(len(new_wh_2_to_wh4), 1)
        new_wh_3_to_wh4 = new_resupply_route.filtered(lambda r: "WH 3" in r.name)
        self.assertEqual(len(new_wh_3_to_wh4), 1)
        # Check reassignment of routes:
        self.assertIn(new_wh_1_to_wh4, self.product.route_ids)
        self.assertIn(new_wh_2_to_wh4, self.category.route_ids)
        self.assertIn(new_wh_3_to_wh4, wh_4.route_ids)

    def test_06_enable_push_from_preexisting_wh(self):
        """Test that enabling resupply push from an existing warehouse
        creates picking types needed and succeeds creating routes."""
        # Simulate a warehouse that predates this addon, regardless of other modules.
        self.wh_0.write(
            {
                "out_inter_wh_internal_type_id": False,
                "out_inter_wh_external_type_id": False,
            }
        )
        self.assertFalse(self.wh_0.out_inter_wh_internal_type_id)
        self.assertFalse(self.wh_0.out_inter_wh_external_type_id)
        self.wh_1.write(
            {
                "resupply_wh_ids": [(6, 0, [self.wh_0.id])],
            }
        )
        self.wh_1.invalidate_recordset()
        self.assertFalse(self.wh_0.out_inter_wh_internal_type_id)
        self.assertFalse(self.wh_0.out_inter_wh_external_type_id)
        self.wh_1.write({"resupply_wh_push": True})
        self.wh_1.action_recreate_resupply_routes()
        self.wh_1.invalidate_recordset()
        self.assertTrue(self.wh_0.out_inter_wh_internal_type_id)
        self.assertTrue(self.wh_0.out_inter_wh_external_type_id)
        r_wh_0_to_wh_1 = self.wh_1.resupply_route_ids
        self.assertEqual(len(r_wh_0_to_wh_1), 1)
        self.assertIn(
            self.wh_0.out_inter_wh_internal_type_id,
            r_wh_0_to_wh_1.mapped("rule_ids.picking_type_id"),
        )

    def test_07_apply_to_external_wh(self):
        """Test enabling resupply push from an external warehouse
        (belonging to another company)"""
        self.assertEqual(len(self.wh_2.resupply_route_ids), 1)
        route_wh_1_to_wh_2 = self.wh_2.resupply_route_ids
        self.assertIn("push", route_wh_1_to_wh_2.rule_ids.mapped("action"))
        self.wh_2.write({"resupply_wh_ids": [(4, self.wh_comp_2.id)]})
        self.assertEqual(len(self.wh_2.resupply_route_ids), 2)
        route_wh_comp_2_to_wh_2 = self.wh_2.resupply_route_ids - route_wh_1_to_wh_2
        # Not supported yet as explained in the ROADMAP so falling back to standard.
        self.assertNotIn("push", route_wh_comp_2_to_wh_2.rule_ids.mapped("action"))

    def test_08_push_rule_triggered_by_manual_picking(self):
        """Test that the push rule (with warehouse_id=False) is triggered when
        a manual inter-warehouse picking is validated, not via procurement.

        The push rule must have warehouse_id=False so it applies regardless of
        the warehouse context of the move. The correct destination warehouse is
        resolved via the push_domain, which filters by the picking's delivery
        address (partner_id) matching the destination warehouse's address.
        """
        push_rule = self.route_wh_1_to_wh_2.rule_ids.filtered(
            lambda r: r.action == "push"
        )
        self.assertFalse(push_rule.warehouse_id)
        transit_location = push_rule.location_src_id

        # Create a manual delivery picking from wh_1 to the transit location,
        # with partner_id matching wh_2 so push_domain selects the right rule.
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.wh_1.out_inter_wh_internal_type_id.id,
                "location_id": self.wh_1.lot_stock_id.id,
                "location_dest_id": transit_location.id,
                "partner_id": self.wh_2.partner_id.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom": self.product.uom_id.id,
                            "product_uom_qty": 5.0,
                            "location_id": self.wh_1.lot_stock_id.id,
                            "location_dest_id": transit_location.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        picking.move_line_ids.write({"picked": True})
        picking._action_done()
        self.assertEqual(picking.state, "done")

        # The push rule should have created a receipt at wh_2
        receipt_move = picking.move_ids.move_dest_ids
        self.assertEqual(len(receipt_move), 1)
        self.assertEqual(receipt_move.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(receipt_move.location_id, transit_location)
        self.assertEqual(receipt_move.location_dest_id, self.wh_2.lot_stock_id)
        self.assertEqual(receipt_move.state, "assigned")

    def test_09_resupply_from_wh_push_multiple_wh_supplied(self):
        # Check pull rule has partner_address_id set from wh_5 partner_id
        pull_rule_wh5 = self.route_wh_1_to_wh_5.rule_ids.filtered(
            lambda x: x.action == "pull"
        )
        self.assertEqual(pull_rule_wh5.partner_address_id, self.wh_5.partner_id)
        # Check push rule has push_domain has partner_id from wh_5
        push_rule_wh5 = self.route_wh_1_to_wh_5.rule_ids.filtered(
            lambda x: x.action == "push"
        )
        self.assertEqual(
            push_rule_wh5.push_domain,
            f"[('partner_id', '=', {self.wh_5.partner_id.id})]",
        )

        moves = self._run_procurement(self.product, self.wh_2, 5)
        # We expect only the delivery from wh 1 to wh 2.
        self.assertEqual(len(moves), 1)
        delivery_from_wh_1 = moves
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(
            delivery_from_wh_1.picking_type_id, self.wh_1.out_inter_wh_internal_type_id
        )
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first move create the next one
        self._validate_picking(delivery_from_wh_1.picking_id)
        self.assertEqual(delivery_from_wh_1.state, "done")
        receipt_at_wh_2 = delivery_from_wh_1.move_dest_ids
        self.assertEqual(len(receipt_at_wh_2), 1)
        self.assertEqual(receipt_at_wh_2.state, "assigned")
        self.assertEqual(receipt_at_wh_2.picking_type_id, self.wh_2.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_2.location_id
        )
        self._validate_picking(receipt_at_wh_2.picking_id)
        self.assertEqual(receipt_at_wh_2.state, "done")

        moves = self._run_procurement(self.product, self.wh_5, 5)
        # We expect only the delivery from wh 1 to wh 5.
        self.assertEqual(len(moves), 1)
        delivery_from_wh_1 = moves
        self.assertEqual(delivery_from_wh_1.picking_type_id.code, "outgoing")
        self.assertEqual(
            delivery_from_wh_1.picking_type_id, self.wh_1.out_inter_wh_internal_type_id
        )
        self.assertEqual(delivery_from_wh_1.location_dest_id.usage, "transit")
        # Validating the first move create the next one
        self._validate_picking(delivery_from_wh_1.picking_id)
        self.assertEqual(delivery_from_wh_1.state, "done")
        receipt_at_wh_5 = delivery_from_wh_1.move_dest_ids
        self.assertEqual(len(receipt_at_wh_5), 1)
        self.assertEqual(receipt_at_wh_5.state, "assigned")
        self.assertEqual(receipt_at_wh_5.picking_type_id, self.wh_5.in_type_id)
        self.assertEqual(
            delivery_from_wh_1.location_dest_id, receipt_at_wh_5.location_id
        )
        self._validate_picking(receipt_at_wh_5.picking_id)
        self.assertEqual(receipt_at_wh_5.state, "done")
