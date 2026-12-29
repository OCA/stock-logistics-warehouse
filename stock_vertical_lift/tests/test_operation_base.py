# Copyright 2026 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user
from odoo.tools import mute_logger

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
        with patch.object(type(operation), "on_barcode_scanned") as scanned:
            operation.action_scan_barcode("fake-barcode")
            scanned.assert_called_once_with("fake-barcode")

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
    def test_stock_operator_can_switch_without_configuration_write(self):
        operator = new_test_user(
            self.env,
            login="vertical_lift_operator",
            groups="base.group_user,stock.group_stock_user",
        )
        shuttle = self.shuttle.with_user(operator)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            shuttle.write({"server": "not-allowed"})
        action = shuttle.switch_put()
        self.assertEqual(shuttle.mode, "put")
        self.assertEqual(action["res_model"], "vertical.lift.operation.put")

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
