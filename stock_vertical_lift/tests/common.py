# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).


from odoo import fields

from odoo.addons.stock_location_tray.tests import common


def load_vertical_lift_demo(env):
    common.load_tray_demo(env)
    common.load_demo_fixture(
        env,
        "stock_vertical_lift",
        (
            "demo/stock_location_demo.xml",
            "demo/vertical_lift_shuttle_demo.xml",
            "demo/product_demo.xml",
            "demo/stock_quant_demo.xml",
            "demo/stock_picking_demo.xml",
        ),
        (
            "stock_vertical_lift.stock_vertical_lift_demo_shuttle_1",
            "stock_vertical_lift.product_running_socks",
            "stock_vertical_lift.partner_vertical_lift_demo",
            "stock_vertical_lift.stock_picking_out_demo_vertical_lift_1",
            "stock_vertical_lift.stock_picking_in_demo_vertical_lift_1",
        ),
    )


class VerticalLiftCase(common.LocationTrayTypeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        load_vertical_lift_demo(cls.env)
        cls.shuttle = cls.env.ref(
            "stock_vertical_lift.stock_vertical_lift_demo_shuttle_1"
        )
        cls.product_socks = cls.env.ref("stock_vertical_lift.product_running_socks")
        cls.product_recovery = cls.env.ref("stock_vertical_lift.product_recovery_socks")
        cls.vertical_lift_loc = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift"
        )
        cls.stock_location = cls.env.ref("stock.stock_location_stock")
        cls.customers_location = cls.env.ref("stock.stock_location_customers")
        cls.location_1a = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1a"
        )
        cls.location_1a_x1y1 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1a_x1y1"
        )
        cls.location_1a_x2y1 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1a_x2y1"
        )
        cls.location_1a_x3y1 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1a_x3y1"
        )
        cls.location_1a_x1y2 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1a_x1y2"
        )
        cls.location_1b = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1b"
        )
        cls.location_1b_x1y1 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1b_x1y1"
        )
        cls.location_1b_x1y2 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_1b_x1y2"
        )
        cls.location_2a = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_2a"
        )
        cls.location_2a_x1y1 = cls.env.ref(
            "stock_vertical_lift.stock_location_vertical_lift_demo_tray_2a_x1y1"
        )

    @classmethod
    def _update_qty_in_location(
        cls, location, product, quantity, package=None, lot=None
    ):
        quants = cls.env["stock.quant"]._gather(
            product, location, lot_id=lot, package_id=package, strict=True
        )
        # this method adds the quantity to the current quantity, so remove it
        quantity -= sum(quants.mapped("quantity"))
        cls.env["stock.quant"]._update_available_quantity(
            product, location, quantity, package_id=package, lot_id=lot
        )

    def _open_screen(self, mode, shuttle=None):
        getattr(shuttle or self.shuttle, f"switch_{mode}")()
        # opening the screen can do some initialization for the steps
        action = (shuttle or self.shuttle).action_open_screen()
        return self.env[action["res_model"]].browse(action["res_id"])

    @classmethod
    def _create_simple_picking_out(cls, product, quantity):
        stock_loc = cls.env.ref("stock.stock_location_stock")
        customer_loc = cls.env.ref("stock.stock_location_customers")
        picking_type = cls.env.ref("stock.picking_type_out")
        partner = cls.env.ref("stock_vertical_lift.partner_vertical_lift_demo")
        return cls.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "partner_id": partner.id,
                "location_id": stock_loc.id,
                "location_dest_id": customer_loc.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "uom_id": product.uom_id.id,
                            "product_uom_qty": quantity,
                            "picking_type_id": picking_type.id,
                            "location_id": stock_loc.id,
                            "location_dest_id": customer_loc.id,
                        },
                    )
                ],
            }
        )

    @classmethod
    def _create_simple_picking_in(cls, product, quantity, dest_location):
        supplier_loc = cls.env.ref("stock.stock_location_suppliers")
        picking_type = cls.env.ref("stock.picking_type_in")
        partner = cls.env.ref("stock_vertical_lift.partner_vertical_lift_demo")
        return cls.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "partner_id": partner.id,
                "location_id": supplier_loc.id,
                "location_dest_id": dest_location.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "uom_id": product.uom_id.id,
                            "product_uom_qty": quantity,
                            "picking_type_id": picking_type.id,
                            "location_id": supplier_loc.id,
                            "location_dest_id": dest_location.id,
                        },
                    )
                ],
            }
        )

    @classmethod
    def _create_stock_quants(cls, products):
        """Create a stock.quant and schedule an inventory count for it.

        Products is a list of tuples (bin location, product).

        The count is scheduled ("Request a Count" with "Leave Empty") without
        setting the inventory quantity, so `inventory_quantity_set` stays False.
        This is what puts the quant in the vertical lift inventory queue.
        """
        stock_quants = []
        for location, product in products:
            current_stock_quant = cls.env["stock.quant"].create(
                {
                    "product_id": product.id,
                    "location_id": location.id,
                }
            )
            current_stock_quant.with_context(inventory_mode=True).write(
                {"inventory_date": fields.Date.context_today(current_stock_quant)}
            )
            stock_quants.append(current_stock_quant)
        return stock_quants

    def _test_button_release(self, move_lines, expected_state):
        # for the test, we'll consider all the lines has been delivered
        move_lines.picking_id.button_validate()
        # release, no further operation in queue
        operation = self.shuttle._operation_for_mode()
        # the release button can be used only in the state... release
        operation.state = "release"
        result = operation.button_release()
        self.assertEqual(operation.state, expected_state)
        self.assertFalse(operation.current_move_line_id)
        expected_result = {
            "effect": {
                "fadeout": "slow",
                "message": self.env._("Congrats, you cleared the queue!"),
                "img_url": "/web/static/src/img/smile.svg",
                "type": "rainbow_man",
            }
        }
        self.assertEqual(result, expected_result)
