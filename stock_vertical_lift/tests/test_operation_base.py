# Copyright 2026 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import Command
from odoo.tools import mute_logger

from ..models.vertical_lift_operation_base import extract_and_action_done
from .common import VerticalLiftCase

SHUTTLE_LOGGER = "odoo.addons.stock_vertical_lift.models.vertical_lift_shuttle"


class TestVerticalLiftOperationBase(VerticalLiftCase):
    """Cover base / transfer abstract methods that aren't exercised by the
    mode-specific tests: onchange dispatch, switch_* delegation and the
    early-return guards on the action buttons.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.picking_out = cls.env.ref(
            "stock_vertical_lift.stock_picking_out_demo_vertical_lift_1"
        )
        cls.out_move_line = cls.picking_out.move_line_ids[0]

    @mute_logger(SHUTTLE_LOGGER)
    def test_onchange(self):
        operation = self._open_screen("pick")
        # With _barcode_scanned: the override returns the current record values.
        result = operation.onchange(
            {"_barcode_scanned": "fake-barcode"},
            ["_barcode_scanned"],
            {},
        )
        self.assertIn("value", result)
        # Without _barcode_scanned: the guard takes the False branch and
        # delegates to super(), which is a no-op for an empty change set.
        result = operation.onchange({}, [], {})
        self.assertIsInstance(result, dict)

    @mute_logger(SHUTTLE_LOGGER)
    def test_operation_switch(self):
        operation = self._open_screen("pick")
        # Switch to PUT
        operation.switch_put()
        self.assertEqual(self.shuttle.mode, "put")
        # Switch to Inventory
        operation.switch_inventory()
        self.assertEqual(self.shuttle.mode, "inventory")
        # Switch to PICK
        operation.switch_pick()
        self.assertEqual(self.shuttle.mode, "pick")

    @mute_logger(SHUTTLE_LOGGER)
    def test_button_when_wrong_state(self):
        # The buttons must do nothing
        # if not in the correct state
        operation = self._open_screen("pick")
        self.assertNotIn(operation.state, ("save", "release"))
        previous_state = operation.state

        # button_save
        self.assertIsNone(operation.button_save())
        self.assertEqual(operation.state, previous_state)

        # button_release
        self.assertIsNone(operation.button_release())
        self.assertEqual(operation.state, previous_state)

        # button_save_and_release
        self.assertIsNone(operation.button_save_and_release())
        self.assertEqual(operation.state, previous_state)

    @mute_logger(SHUTTLE_LOGGER)
    def test_send_notification_refresh_broadcasts_on_plain_channel(self):
        """The refresh notification must be sent on the plain channel string.

        It has to match exactly what the webclient subscribes to via
        ``busService.addChannel("notify_vertical_lift_screen")`` in
        vertical_lift.esm.js. Sending it through
        ``self.env.user._bus_send(..., subchannel=channel)`` would target the
        composite channel ``(self.env.user.partner_id, channel)``, which the
        webclient never subscribes to, and would anyway be scoped to
        whichever user/context triggered the call (e.g. the public user for
        hardware callbacks), not the operator's browser session.
        """
        operation = self._open_screen("pick")
        expected_params = operation._get_user_notification_params()

        with patch.object(
            type(self.env["bus.bus"]), "_sendone", autospec=True
        ) as sendone:
            operation._send_notification_refresh()

        sendone.assert_called_once_with(
            self.env["bus.bus"],
            "notify_vertical_lift_screen",
            "notification",
            {"action": "refresh", "params": expected_params},
        )

    def test_extract_and_action_done_several_moves_of_picking(self):
        """Several moves extracted from a picking having other moves are
        validated together in a single new transfer."""
        product_other = self.env["product.product"].create(
            {"name": "Other product", "is_storable": True}
        )
        products = self.product_socks | self.product_recovery | product_other
        for product in products:
            self._update_qty_in_location(self.stock_location, product, 10)
        picking_type = self.env.ref("stock.picking_type_out")
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "location_id": self.stock_location.id,
                "location_dest_id": self.customers_location.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.name,
                            "product_id": product.id,
                            "product_uom": product.uom_id.id,
                            "product_uom_qty": 5,
                            "location_id": self.stock_location.id,
                            "location_dest_id": self.customers_location.id,
                        }
                    )
                    for product in products
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            self.assertEqual(move.state, "assigned")
        moves_todo = picking.move_ids.filtered(lambda m: m.product_id != product_other)
        moves_todo.picked = True
        extract_and_action_done(moves_todo)
        for move in moves_todo:
            self.assertEqual(move.state, "done")
        new_picking = moves_todo.picking_id
        self.assertEqual(len(new_picking), 1)
        self.assertNotEqual(new_picking, picking)
        self.assertEqual(new_picking.backorder_id, picking)
        self.assertEqual(new_picking.state, "done")
        # the remaining move stays in the original transfer
        self.assertEqual(picking.move_ids.product_id, product_other)
        self.assertEqual(picking.state, "assigned")
