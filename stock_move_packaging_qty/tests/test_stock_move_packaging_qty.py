# Copyright 2021 ForgeFlow S.L. (https://www.forgeflow.com)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

import logging

from lxml import html as html_parser

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestStockMovePackagingQty(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.group_ids |= cls.env.ref("uom.group_uom")
        cls.partner = cls.env["res.partner"].create({"name": "Packaging customer"})
        cls.product = cls.env["product.product"].create(
            {
                "name": "Test product",
                "type": "consu",
                "is_storable": True,
                "tracking": "none",
                "uom_id": cls.env.ref("uom.product_uom_unit").id,
            }
        )
        cls.packaging = cls.env["uom.uom"].create(
            {
                "name": "Test packaging",
                "relative_uom_id": cls.product.uom_id.id,
                "relative_factor": 5.0,
            }
        )
        cls.product.uom_ids = [Command.link(cls.packaging.id)]
        cls.wh = cls.env["stock.warehouse"].create(
            {"name": "Base Warehouse", "code": "TESTWH"}
        )
        cls.uom_unit = cls.product.uom_id
        cls.customer_location = cls.env.ref("stock.stock_location_customers")
        cls.supplier_location = cls.env.ref("stock.stock_location_suppliers")
        cls.picking_type_out = cls.env.ref("stock.picking_type_out")
        cls.pack_location = cls.env.ref("stock.location_pack_zone")
        cls.stock_location = cls.env.ref("stock.stock_location_stock")

    def test_product_packaging_quantity(self):
        """Test product packaging quantity workflow in stock move lines."""
        picking_f = Form(self.env["stock.picking"])
        picking_f.partner_id = self.partner
        picking_f.picking_type_id = self.picking_type_out
        with picking_f.move_ids.new() as move_f:
            move_f.location_id = self.stock_location  # Force WH/Stock location
            move_f.product_id = self.product
            move_f.product_uom_qty = 1.0
            move_f.packaging_uom_id = self.packaging
        picking = picking_f.save()
        self.assertEqual(picking.state, "draft")
        self.assertEqual(picking.move_ids.packaging_uom_qty, 0.2)
        picking.action_confirm()
        picking.action_assign()
        # No quant to reserve
        self.assertEqual(picking.move_ids.product_packaging_quantity, 0.0)
        picking.do_unreserve()
        # Add quant
        self.env["stock.quant"]._update_available_quantity(
            self.product, self.stock_location, 10
        )
        # Disable Automatic Done Packaging Calculation
        picking.picking_type_id.automatic_done_packaging_calculation = False
        picking.action_assign()
        self.assertEqual(picking.move_ids.product_packaging_quantity, 0.0)
        picking.do_unreserve()
        # Re-Enable Automatic Done Packaging Calculation
        picking.picking_type_id.automatic_done_packaging_calculation = True
        # Initial packaging quantity should be set
        picking.action_assign()
        self.assertEqual(picking.move_ids.product_packaging_quantity, 0.2)
        picking.picking_type_id.automatic_done_packaging_calculation = False
        # Allow to modify the packaging quantity
        picking.move_ids.write({"product_packaging_quantity": 1.0})
        picking.move_ids.write({"quantity": 2.0})
        self.assertRecordValues(
            picking.move_ids,
            [
                {
                    "product_id": self.product.id,
                    "packaging_uom_id": self.packaging.id,
                    "packaging_uom_qty": 0.2,
                    "product_packaging_quantity": 1.0,
                    "product_uom_qty": 1,
                    "quantity": 2.0,
                }
            ],
        )
        picking.button_validate()

    def test_product_packaging_quantity_propagation(self):
        """Test product packaging quantity is propagated to the dest move lines."""
        self.pack_location.active = True
        picking_step2 = self.env["stock.picking"].create(
            {
                "partner_id": self.partner.id,
                "location_id": self.pack_location.id,
                "location_dest_id": self.customer_location.id,
                "picking_type_id": self.picking_type_out.id,
            }
        )
        dest = self.env["stock.move"].create(
            {
                "product_id": self.product.id,
                "product_uom_qty": 10,
                "product_uom": self.product.uom_id.id,
                "picking_id": picking_step2.id,
                "location_id": self.pack_location.id,
                "location_dest_id": self.customer_location.id,
                "state": "waiting",
                "procure_method": "make_to_order",
                "packaging_uom_id": self.packaging.id,
            }
        )
        picking_step1 = self.env["stock.picking"].create(
            {
                "partner_id": self.partner.id,
                "location_id": self.stock_location.id,
                "location_dest_id": self.pack_location.id,
                "picking_type_id": self.picking_type_out.id,
            }
        )
        self.env["stock.move"].create(
            {
                "product_id": self.product.id,
                "product_uom_qty": 10,
                "product_uom": self.product.uom_id.id,
                "picking_id": picking_step1.id,
                "location_id": self.stock_location.id,
                "location_dest_id": self.pack_location.id,
                "move_dest_ids": [(4, dest.id)],
                "state": "confirmed",
                "packaging_uom_id": self.packaging.id,
            }
        )
        self.env["stock.quant"]._update_available_quantity(
            self.product, self.stock_location, 10
        )
        # Step 1
        picking_step1.action_confirm()
        picking_step1.action_assign()
        # Force the packaging quantity to 3.0 to test propagation
        picking_step1.move_ids.write({"product_packaging_quantity": 3.0})
        picking_step1.button_validate()
        self.assertRecordValues(
            picking_step1.move_ids,
            [
                {
                    "product_id": self.product.id,
                    "packaging_uom_id": self.packaging.id,
                    "packaging_uom_qty": 2.0,
                    "product_uom_qty": 10.0,
                    "quantity": 10.0,
                    "product_packaging_quantity": 3.0,
                }
            ],
        )
        # Step 2
        picking_step2.action_confirm()
        picking_step2.action_assign()
        self.assertRecordValues(
            picking_step2.move_ids,
            [
                {
                    "product_id": self.product.id,
                    "packaging_uom_id": self.packaging.id,
                    "packaging_uom_qty": 2.0,
                    "product_uom_qty": 10.0,
                    "quantity": 10.0,
                    "product_packaging_quantity": 3.0,
                }
            ],
        )

    def _pack_product(self, name, tracking="none"):
        return self.env["product.product"].create(
            {
                "name": name,
                "is_storable": True,
                "tracking": tracking,
                "uom_id": self.uom_unit.id,
                "uom_ids": [Command.link(self.packaging.id)],
            }
        )

    def _pack_move(
        self,
        quantity=10,
        *,
        product=None,
        packaging=None,
        source=None,
        destination=None,
        operation=None,
        **values,
    ):
        product = self.product if product is None else product
        product.ensure_one()
        source = source or self.stock_location
        destination = destination or self.customer_location
        operation = operation or self.picking_type_out
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": operation.id,
                "location_id": source.id,
                "location_dest_id": destination.id,
                "partner_id": self.partner.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "product_id": product.id,
                "product_uom": product.uom_id.id,
                "product_uom_qty": quantity,
                "packaging_uom_id": (
                    self.packaging if packaging is None else packaging
                ).id
                if packaging is not False
                else False,
                "location_id": source.id,
                "location_dest_id": destination.id,
                "picking_id": picking.id,
                **values,
            }
        )
        return move

    def _pack_reserve(self, move, quantity=None, **dimensions):
        stock_quantity = move.product_uom_qty if quantity is None else quantity
        if stock_quantity:
            self.env["stock.quant"]._update_available_quantity(
                move.product_id, move.location_id, stock_quantity, **dimensions
            )
        move.picking_id.action_confirm()
        move.picking_id.action_assign()
        self.assertTrue(move.move_line_ids)
        return move.move_line_ids

    def _pack_finish(self, move):
        move.picked = True
        move.picking_id._action_done()
        self.assertEqual(move.state, "done")

    def _pack_chain(self, quantity=10, **values):
        self.pack_location.active = True
        target = self._pack_move(quantity, source=self.pack_location, **values)
        target.procure_method = "make_to_order"
        origin = self._pack_move(
            quantity,
            destination=self.pack_location,
            move_dest_ids=[Command.link(target.id)],
            **values,
        )
        return origin, target

    def test_no_packaging_selected(self):
        move = self._pack_move(packaging=False)
        self._pack_reserve(move)
        self.assertEqual(move.packaging_uom_id, self.product.uom_id)
        self.assertFalse(move.has_packaging)
        self.assertEqual(move.product_packaging_quantity, 0)
        self._pack_finish(move)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.stock_location
            ),
            0,
        )

    def test_toggle_automatic_calculation_existing_and_new_lines(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        self.assertEqual(line.product_packaging_quantity, 2)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.product_packaging_quantity = 3.75
        line.quantity = 5
        self.assertEqual(line.product_packaging_quantity, 3.75)
        move.picking_type_id.automatic_done_packaging_calculation = True
        self.assertEqual(line.product_packaging_quantity, 3.75)
        line.quantity = 10
        self.assertEqual(line.product_packaging_quantity, 2)
        move.picking_type_id.automatic_done_packaging_calculation = False
        other = self._pack_move(5)
        self._pack_reserve(other)
        self.assertEqual(other.product_packaging_quantity, 0)

    def test_fractional_planned_and_actual_quantities(self):
        for quantity in (5, 2.5, 0.125):
            with self.subTest(quantity=quantity):
                move = self._pack_move(quantity)
                self._pack_reserve(move)
                self.assertAlmostEqual(
                    move.packaging_uom_qty,
                    self.uom_unit._compute_quantity(quantity, self.packaging),
                )
                self.assertAlmostEqual(
                    move.product_packaging_quantity, move.quantity / 5
                )
                move.picking_type_id.automatic_done_packaging_calculation = False
                move.product_packaging_quantity = 3.75
                self.assertAlmostEqual(
                    move.packaging_uom_qty,
                    self.uom_unit._compute_quantity(quantity, self.packaging),
                )
                self.assertEqual(move.product_packaging_quantity, 3.75)
                move.picking_type_id.automatic_done_packaging_calculation = True

    def test_manual_count_survives_zero_stock_quantity(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.product_packaging_quantity = 3.75
        line.quantity = 0
        self.assertEqual(line.product_packaging_quantity, 3.75)
        self.assertEqual(move.product_packaging_quantity, 3.75)

    def test_move_count_can_be_cleared_to_zero(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        move.product_packaging_quantity = 3.75
        self.assertEqual(line.product_packaging_quantity, 3.75)
        move.product_packaging_quantity = 0
        self.assertEqual(line.product_packaging_quantity, 0)
        move.invalidate_recordset(["product_packaging_quantity"])
        self.assertEqual(move.product_packaging_quantity, 0)

    def test_packaging_change_and_removal_recalculate(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        larger = self.env["uom.uom"].create(
            {
                "name": "Box of ten",
                "relative_uom_id": self.uom_unit.id,
                "relative_factor": 10,
            }
        )
        move.packaging_uom_id = larger
        self.assertEqual(line.product_packaging_quantity, 1)
        move.packaging_uom_id = False
        self.assertEqual(line.product_packaging_quantity, 0)
        move.picking_type_id.automatic_done_packaging_calculation = False
        move.packaging_uom_id = self.packaging
        line.product_packaging_quantity = 3.75
        move.packaging_uom_id = False
        self.assertEqual(line.product_packaging_quantity, 0)
        self.env.flush_all()
        move.invalidate_recordset(["packaging_uom_id", "has_packaging"])
        line.invalidate_recordset(["product_packaging_quantity"])
        self.assertEqual(move.packaging_uom_id, self.product.uom_id)
        self.assertFalse(move.has_packaging)
        self.assertEqual(line.product_packaging_quantity, 0)

    def test_line_unit_conversion(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        line.write({"product_uom_id": self.packaging.id, "quantity": 2})
        self.assertEqual(line.quantity_product_uom, 10)
        self.assertEqual(line.product_packaging_quantity, 2)
        self.assertEqual(line.packaging_uom_qty, 2)

    def test_product_change_resets_native_packaging(self):
        move = self._pack_move()
        other = self._pack_product("Second product")
        with Form(move.picking_id) as form:
            with form.move_ids.edit(0) as item:
                item.product_id = other
        self.assertEqual(move.product_id, other)
        self.assertEqual(move.packaging_uom_id, move.product_uom)
        self.assertFalse(move.move_line_ids)
        self.assertEqual(move.product_packaging_quantity, 0)
        with self.assertRaises(UserError), self.cr.savepoint():
            self.env["uom.uom"].create(
                {"name": "Missing reference", "relative_factor": 5}
            )

    def test_multiple_line_totals_and_ambiguous_inverse(self):
        move = self._pack_move()
        first = self._pack_reserve(move)
        first.quantity = 5
        second = first.copy({"quantity": 5})
        move.picking_type_id.automatic_done_packaging_calculation = False
        first.product_packaging_quantity = 1.25
        second.product_packaging_quantity = 2.5
        self.assertEqual(move.product_packaging_quantity, 3.75)
        with self.assertRaises(UserError), self.cr.savepoint():
            move.product_packaging_quantity = 4
        self.assertEqual(move.product_packaging_quantity, 3.75)

    def test_reservation_repetition_and_unreservation(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.product_packaging_quantity = 3.75
        ids = move.move_line_ids.ids
        for _index in range(2):
            move.picking_id.action_assign()
            self.assertEqual(move.move_line_ids.ids, ids)
            self.assertEqual(move.product_packaging_quantity, 3.75)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.stock_location
            ),
            0,
        )
        move.picking_id.do_unreserve()
        self.assertFalse(move.move_line_ids)
        self.assertEqual(move.product_packaging_quantity, 0)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.stock_location
            ),
            10,
        )

    def test_partial_source_does_not_copy_full_manual_count(self):
        origin, target = self._pack_chain(10)
        self._pack_reserve(origin)
        origin.product_packaging_quantity = 3.75
        self._pack_finish(origin)
        target.product_uom_qty = 5
        target.picking_id.action_confirm()
        target.picking_id.action_assign()
        self.assertEqual(target.quantity, 5)
        self.assertEqual(target.product_packaging_quantity, 1)

    def test_partial_chain_preserves_actual_packaging_count(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                product = self._pack_product(f"Partial chain {automatic}")
                origin, target = self._pack_chain(10, product=product)
                self.picking_type_out.automatic_done_packaging_calculation = automatic
                line = self._pack_reserve(origin)
                line.write({"quantity": 5, "product_packaging_quantity": 1.5})
                self._pack_finish(origin)
                self.assertEqual(origin.product_packaging_quantity, 1.5)
                target.picking_id.action_assign()
                _logger.info(
                    "PARTIAL_CHAIN_ORIGINS %s",
                    target.move_orig_ids.read(
                        ["state", "quantity", "product_packaging_quantity"]
                    ),
                )
                _logger.info(
                    "PARTIAL_CHAIN automatic=%s units=%s actual_boxes=%s "
                    "origin_units=%s origin_boxes=%s",
                    automatic,
                    target.quantity,
                    target.product_packaging_quantity,
                    origin.quantity,
                    origin.product_packaging_quantity,
                )
                self.assertEqual(target.quantity, 5)
                self.assertEqual(target.product_packaging_quantity, 1.5)
                target.picking_id.action_assign()
                self.assertEqual(target.product_packaging_quantity, 1.5)
                self._pack_finish(target)
                self.assertEqual(target.product_packaging_quantity, 1.5)

    def test_cancelled_remainder_ordered_packaging_totals(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        self.picking_type_out.automatic_done_packaging_calculation = False
        line.write({"quantity": 5, "product_packaging_quantity": 1.5})
        self._pack_finish(move)
        backorder = self.env["stock.picking"].search(
            [("backorder_id", "=", move.picking_id.id)]
        )
        self.assertEqual(len(backorder), 1)
        backorder.action_cancel()
        self.assertEqual(move.state, "done")
        self.assertEqual(backorder.move_ids.state, "cancel")
        actual = next(iter(line._get_aggregated_product_quantities().values()))
        _logger.info(
            "CANCELLED_REMAINDER units_ordered=%s boxes_ordered=%s actual_boxes=%s",
            actual["qty_ordered"],
            actual["packaging_qty_ordered"],
            actual["packaging_quantity"],
        )
        self.assertEqual(actual["qty_ordered"], 10)
        self.assertEqual(actual["packaging_qty_ordered"], 2)
        self.assertEqual(actual["quantity"], 5)
        self.assertEqual(actual["packaging_quantity"], 1.5)
        strict = next(
            iter(line._get_aggregated_product_quantities(strict=True).values())
        )
        self.assertEqual(strict["qty_ordered"], 5)
        self.assertEqual(strict["packaging_qty_ordered"], 1)
        self.assertEqual(strict["packaging_quantity"], 1.5)
        rendered, _kind = (
            self.env["ir.actions.report"]
            .with_context(lang="en_US")
            ._render_qweb_html("stock.action_report_delivery", move.picking_id.ids)
        )
        document = html_parser.fromstring(rendered)
        ordered = document.xpath("//td[@name='move_line_aggregated_qty_ordered']")[0]
        delivered = document.xpath("//td[@name='move_line_aggregated_quantity']")[0]
        self.assertEqual(float(ordered.xpath("./span[1]/text()")[0]), 10)
        self.assertEqual(
            float(ordered.xpath(".//span[contains(@class, 'text-muted')]/text()")[0]),
            2,
        )
        self.assertIn("1.5", delivered.text_content())

    def test_partial_chain_second_backorder_preserves_actual_count(self):
        for automatic, first_count, usage in (
            (False, 1.5, "internal"),
            (True, 1.5, "internal"),
            (False, 9, "internal"),
            (False, 1.5, "transit"),
            (True, 1.5, "transit"),
        ):
            with self.subTest(
                automatic=automatic, first_count=first_count, usage=usage
            ):
                if usage == "transit":
                    self.pack_location = self.env["stock.location"].create(
                        {
                            "name": "Transit packaging stage",
                            "usage": "transit",
                            "company_id": self.env.company.id,
                        }
                    )
                product = self._pack_product(f"Second chain batch {automatic}")
                origin, target = self._pack_chain(10, product=product)
                self.picking_type_out.automatic_done_packaging_calculation = automatic
                self._pack_reserve(origin).write(
                    {"quantity": 5, "product_packaging_quantity": 1.5}
                )
                self._pack_finish(origin)
                target.picking_id.action_assign()
                target.product_packaging_quantity = first_count
                self._pack_finish(target)
                remaining_origin = origin.picking_id.backorder_ids.move_ids
                remaining_target = target.picking_id.backorder_ids.move_ids
                self.assertEqual(len(remaining_origin), 1)
                self.assertEqual(len(remaining_target), 1)
                remaining_origin.picking_id.action_assign()
                remaining_origin.product_packaging_quantity = 2.25
                self._pack_finish(remaining_origin)
                remaining_target.picking_id.action_assign()
                _logger.info(
                    "SECOND_CHAIN_BATCH automatic=%s usage=%s units=%s actual_boxes=%s",
                    automatic,
                    usage,
                    remaining_target.quantity,
                    remaining_target.product_packaging_quantity,
                )
                self.assertEqual(remaining_target.quantity, 5)
                self.assertEqual(remaining_target.product_packaging_quantity, 2.25)
                remaining_target.picking_id.action_assign()
                self.assertEqual(remaining_target.product_packaging_quantity, 2.25)
                self._pack_finish(remaining_target)
                self.assertEqual(remaining_target.product_packaging_quantity, 2.25)
                self.assertEqual(target.product_packaging_quantity, first_count)

    def test_partial_chain_does_not_guess_between_available_batches(self):
        self.pack_location.active = True
        self.picking_type_out.automatic_done_packaging_calculation = False
        self.picking_type_out.reservation_method = "manual"
        old = self._pack_move(5, destination=self.pack_location)
        self._pack_reserve(old)
        old.product_packaging_quantity = 1.5
        self._pack_finish(old)
        target = self._pack_move(5, source=self.pack_location)
        target.procure_method = "make_to_order"
        fresh = self._pack_move(
            5,
            destination=self.pack_location,
            move_dest_ids=[Command.link(target.id)],
        )
        target.move_orig_ids = [Command.link(old.id)]
        target.picking_id.action_confirm()
        self._pack_reserve(fresh)
        fresh.product_packaging_quantity = 2.25
        self._pack_finish(fresh)
        self.assertEqual(target.quantity, 5)
        self.assertEqual(target.product_packaging_quantity, 0)

    def test_cancelled_fractional_remainder_preserves_ordered_rounding(self):
        packaging = self.env["uom.uom"].create(
            {
                "name": "Three-unit review packaging",
                "relative_uom_id": self.uom_unit.id,
                "relative_factor": 3,
            }
        )
        product = self._pack_product("Fractional cancellation")
        product.uom_ids = [Command.link(packaging.id)]
        move = self._pack_move(2, product=product, packaging=packaging)
        self.picking_type_out.automatic_done_packaging_calculation = False
        self.picking_type_out.reservation_method = "at_confirm"
        line = self._pack_reserve(move)
        line.write({"quantity": 1, "product_packaging_quantity": 0.5})
        self._pack_finish(move)
        backorder = move.picking_id.backorder_ids
        self.assertEqual(backorder.state, "assigned")
        before = next(iter(line._get_aggregated_product_quantities().values()))
        self.assertEqual(before["qty_ordered"], 2)
        self.assertEqual(before["packaging_qty_ordered"], 0.67)
        backorder.action_cancel()
        after = next(iter(line._get_aggregated_product_quantities().values()))
        _logger.info(
            "FRACTIONAL_CANCEL before_units=%s before_boxes=%s "
            "after_units=%s after_boxes=%s",
            before["qty_ordered"],
            before["packaging_qty_ordered"],
            after["qty_ordered"],
            after["packaging_qty_ordered"],
        )
        self.assertEqual(after["qty_ordered"], 2)
        self.assertEqual(after["packaging_qty_ordered"], 0.67)
        self.assertEqual(after["packaging_quantity"], 0.5)

    def test_multiple_origins_combine_manual_counts(self):
        first, target = self._pack_chain(10)
        first.product_uom_qty = 5
        second = self._pack_move(
            5, destination=self.pack_location, move_dest_ids=[Command.link(target.id)]
        )
        self._pack_reserve(first, 10)
        second.picking_id.action_confirm()
        second.picking_id.action_assign()
        first.product_packaging_quantity = 2
        second.product_packaging_quantity = 3
        self._pack_finish(first)
        self._pack_finish(second)
        target.picking_id.action_confirm()
        target.picking_id.action_assign()
        self.assertEqual(target.quantity, 10)
        self.assertEqual(target.product_packaging_quantity, 5)

    def test_batch_products_do_not_share_counts(self):
        other = self._pack_product("Other product")
        origin_a, target_a = self._pack_chain()
        origin_b, target_b = self._pack_chain(product=other)
        self._pack_reserve(origin_a)
        self._pack_reserve(origin_b)
        origin_a.product_packaging_quantity = 3
        origin_b.product_packaging_quantity = 7
        self._pack_finish(origin_a)
        self._pack_finish(origin_b)
        targets = target_a | target_b
        targets.picking_id.action_assign()
        self.assertEqual(len(targets.move_line_ids), 2)
        self.assertEqual(target_a.quantity, 10)
        self.assertEqual(target_b.quantity, 10)
        self.assertEqual(target_a.product_packaging_quantity, 3)
        self.assertEqual(target_b.product_packaging_quantity, 7)

    def test_chained_different_line_units_preserve_counts(self):
        origin, target = self._pack_chain()
        target.write({"product_uom": self.packaging.id, "product_uom_qty": 2})
        self._pack_reserve(origin)
        origin.product_packaging_quantity = 3
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertEqual(target.quantity, 2)
        self.assertEqual(target.product_packaging_quantity, 3)

    def test_tracking_lots_and_serials(self):
        for tracking, quantity in (("lot", 10), ("serial", 1)):
            with self.subTest(tracking=tracking):
                product = self._pack_product(tracking, tracking)
                origin, target = self._pack_chain(quantity, product=product)
                lot = self.env["stock.lot"].create(
                    {
                        "name": tracking,
                        "product_id": product.id,
                        "company_id": self.env.company.id,
                    }
                )
                self._pack_reserve(origin, lot_id=lot)
                self.assertEqual(origin.move_line_ids.lot_id, lot)
                origin.product_packaging_quantity = 1.5
                self._pack_finish(origin)
                target.picking_id.action_assign()
                self.assertEqual(target.move_line_ids.lot_id, lot)
                self.assertEqual(target.product_packaging_quantity, 1.5)

    def test_packages_and_owners_are_separate(self):
        origin, target = self._pack_chain()
        owner = self.env["res.partner"].create({"name": "Stock owner"})
        package = self.env["stock.package"].create({"name": "Source package"})
        lines = self._pack_reserve(origin, owner_id=owner)
        lines.result_package_id = package
        origin.product_packaging_quantity = 3
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertEqual(target.move_line_ids.package_id, package)
        self.assertEqual(target.move_line_ids.owner_id, owner)
        self.assertEqual(target.product_packaging_quantity, 3)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.pack_location, package_id=package, owner_id=owner
            ),
            0,
        )

    def test_partial_transfer_and_backorder(self):
        move = self._pack_move()
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.write({"quantity": 5, "product_packaging_quantity": 1.5})
        self._pack_finish(move)
        self.assertEqual(move.product_packaging_quantity, 1.5)
        backorder = self.env["stock.picking"].search(
            [("backorder_id", "=", move.picking_id.id)]
        )
        self.assertEqual(len(backorder), 1)
        backorder.action_assign()
        self.assertEqual(backorder.move_ids.product_uom_qty, 5)
        self.assertEqual(backorder.move_ids.product_packaging_quantity, 0)
        backorder.move_ids.product_packaging_quantity = 2.25
        self._pack_finish(backorder.move_ids)
        self.assertEqual(move.product_packaging_quantity, 1.5)
        self.assertEqual(backorder.move_ids.product_packaging_quantity, 2.25)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.stock_location
            ),
            0,
        )

    def test_receipt_delivery_internal_completion(self):
        internal = self.env["stock.location"].create(
            {
                "name": "Internal destination",
                "usage": "internal",
                "location_id": self.wh.view_location_id.id,
            }
        )
        for operation, source, destination in (
            (self.wh.in_type_id, self.supplier_location, self.wh.lot_stock_id),
            (self.wh.out_type_id, self.wh.lot_stock_id, self.customer_location),
            (self.wh.int_type_id, self.wh.lot_stock_id, internal),
        ):
            with self.subTest(operation=operation.code):
                product = self._pack_product(operation.code)
                move = self._pack_move(
                    5,
                    product=product,
                    source=source,
                    destination=destination,
                    operation=operation,
                )
                before = self.env["stock.quant"]._get_available_quantity(
                    product, destination, allow_negative=True
                )
                if source.usage == "internal":
                    self._pack_reserve(move)
                else:
                    move.picking_id.action_confirm()
                    move.quantity = 5
                self.assertEqual(move.product_packaging_quantity, 1)
                self._pack_finish(move)
                self.assertEqual(
                    self.env["stock.quant"]._get_available_quantity(
                        product, destination, allow_negative=True
                    ),
                    before + 5,
                )

    def test_return_and_cancellation(self):
        move = self._pack_move()
        self._pack_reserve(move)
        self._pack_finish(move)
        form = Form(
            self.env["stock.return.picking"].with_context(
                active_id=move.picking_id.id,
                active_ids=move.picking_id.ids,
                active_model="stock.picking",
            )
        )
        wizard = form.save()
        wizard.product_return_moves.quantity = 5
        returned = self.env["stock.picking"].browse(
            wizard.action_create_returns()["res_id"]
        )
        returned.move_ids.quantity = 5
        self.assertEqual(returned.move_ids.product_packaging_quantity, 1)
        self._pack_finish(returned.move_ids)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.product, self.stock_location
            ),
            5,
        )
        cancelled = self._pack_move(5)
        self._pack_reserve(cancelled, 0)
        cancelled.picking_id.action_cancel()
        self.assertEqual(cancelled.state, "cancel")
        self.assertEqual(cancelled.product_packaging_quantity, 0)

    def test_inventory_user_and_configuration_permissions(self):
        user = new_test_user(
            self.env,
            login="packaging.operator",
            groups="stock.group_stock_user,uom.group_uom",
        )
        move = self._pack_move()
        self._pack_reserve(move)
        operator_move = move.with_user(user)
        self.assertEqual(operator_move.product_packaging_quantity, 2)
        operator_move.product_packaging_quantity = 3
        self.assertEqual(operator_move.move_line_ids.product_packaging_quantity, 3)
        with self.assertRaises(AccessError), self.cr.savepoint():
            move.picking_type_id.with_user(
                user
            ).automatic_done_packaging_calculation = False
        operator_move.picked = True
        operator_move.picking_id._action_done()
        self.assertEqual(operator_move.state, "done")
        ordinary = new_test_user(
            self.env, login="packaging.ordinary", groups="base.group_user"
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            move.with_user(ordinary).quantity = 1

    def test_warehouse_company_isolation(self):
        company = self.env["res.company"].create({"name": "Other packaging company"})
        warehouse = (
            self.env["stock.warehouse"]
            .with_company(company)
            .create(
                {
                    "name": "Other warehouse",
                    "code": "PKG2",
                    "company_id": company.id,
                }
            )
        )
        user = new_test_user(
            self.env,
            login="packaging.company.user",
            groups="stock.group_stock_user,uom.group_uom",
            company_id=self.env.company.id,
            company_ids=[Command.set(self.env.company.ids)],
        )
        local = self._pack_move()
        remote = self._pack_move(
            source=warehouse.lot_stock_id,
            operation=warehouse.out_type_id,
            company_id=company.id,
        )
        self._pack_reserve(local)
        self._pack_reserve(remote)
        local.product_packaging_quantity = 3
        remote.product_packaging_quantity = 7
        self.assertEqual(local.product_packaging_quantity, 3)
        self.assertEqual(remote.product_packaging_quantity, 7)
        restricted = remote.with_user(user).with_context(
            allowed_company_ids=user.company_ids.ids
        )
        self.assertFalse(
            self.env["stock.move"].with_user(user).search([("id", "=", remote.id)])
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            restricted.product_packaging_quantity = 9
        with self.assertRaises(AccessError), self.cr.savepoint():
            remote.move_line_ids.with_user(user).product_packaging_quantity = 9
        self.assertEqual(local.product_packaging_quantity, 3)

    def test_views_and_report_actual_decimal_count(self):
        move = self._pack_move()
        self._pack_reserve(move)
        move.product_packaging_quantity = 3.75
        arch = self.env["stock.picking"].get_view(
            self.env.ref("stock.view_picking_form").id, "form"
        )["arch"]
        self.assertIn("product_packaging_quantity", arch)
        self.assertIn("packaging_uom_id", arch)
        reports = self.env["ir.actions.report"].with_context(lang="en_US")
        html, _kind = reports._render_qweb_html(
            "stock.action_report_picking", move.picking_id.ids
        )
        self.assertIn("3.75", html_parser.fromstring(html).text_content())
        self._pack_finish(move)
        html, _kind = reports._render_qweb_html(
            "stock.action_report_delivery", move.picking_id.ids
        )
        self.assertIn("3.75", html_parser.fromstring(html).text_content())

    def test_chained_reassignment_preserves_manual_destination_count(self):
        origin, target = self._pack_chain()
        self._pack_reserve(origin)
        origin.product_packaging_quantity = 3
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertEqual(target.product_packaging_quantity, 3)
        target.picking_type_id.automatic_done_packaging_calculation = False
        target.product_packaging_quantity = 7
        ids = target.move_line_ids.ids
        target.picking_id.action_assign()
        self.assertEqual(target.move_line_ids.ids, ids)
        self.assertEqual(target.product_packaging_quantity, 7)

    def test_same_product_independent_chains_do_not_mix_counts(self):
        origin_a, target_a = self._pack_chain()
        origin_b, target_b = self._pack_chain()
        self._pack_reserve(origin_a)
        self._pack_reserve(origin_b)
        origin_a.product_packaging_quantity = 3
        origin_b.product_packaging_quantity = 7
        self._pack_finish(origin_a)
        self._pack_finish(origin_b)
        (target_a | target_b).picking_id.action_assign()
        self.assertEqual(target_a.product_packaging_quantity, 3)
        self.assertEqual(target_b.product_packaging_quantity, 7)

    def test_distinct_packages_and_owners_keep_distinct_counts(self):
        origin, target = self._pack_chain(20)
        expected = {}
        for suffix, count in (("A", 3), ("B", 7)):
            owner = self.env["res.partner"].create({"name": "Owner " + suffix})
            package = self.env["stock.package"].create({"name": "Package " + suffix})
            self.env["stock.quant"]._update_available_quantity(
                self.product, self.stock_location, 10, owner_id=owner
            )
            origin.picking_id.action_assign()
            line = origin.move_line_ids.filtered_domain([("owner_id", "=", owner.id)])
            self.assertEqual(len(line), 1)
            line.result_package_id = package
            line.product_packaging_quantity = count
            expected[(owner.id, package.id)] = count
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertEqual(len(target.move_line_ids), 2)
        self.assertEqual(
            {
                (line.owner_id.id, line.package_id.id): line.product_packaging_quantity
                for line in target.move_line_ids
            },
            expected,
        )

    def test_empty_zero_demand_and_zero_automatic_count(self):
        move = self._pack_move(0)
        self.assertFalse(move.move_line_ids)
        self.assertEqual(move.product_packaging_quantity, 0)
        move.picking_id.action_confirm()
        self.assertEqual(move.product_packaging_quantity, 0)
        other = self._pack_move()
        line = self._pack_reserve(other)
        line.quantity = 0
        self.assertEqual(line.product_packaging_quantity, 0)
        self.assertEqual(other.product_packaging_quantity, 0)

    def test_initialization_does_not_overwrite_existing_manual_column(self):
        from ..hooks import pre_init_hook

        move = self._pack_move()
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.product_packaging_quantity = 3.75
        self.env.flush_all()
        pre_init_hook(self.env)
        line.invalidate_recordset(["product_packaging_quantity"])
        self.assertEqual(line.product_packaging_quantity, 3.75)

    def test_tracked_delivery_report_uses_manual_count(self):
        self.env.user.group_ids |= self.env.ref("stock.group_lot_on_delivery_slip")
        product = self._pack_product("Tracked report product", "lot")
        move = self._pack_move(product=product)
        lot = self.env["stock.lot"].create(
            {
                "name": "PRINT-LOT",
                "product_id": product.id,
                "company_id": self.env.company.id,
            }
        )
        self._pack_reserve(move, lot_id=lot)
        move.product_packaging_quantity = 3.75
        self._pack_finish(move)
        html, _kind = (
            self.env["ir.actions.report"]
            .with_context(lang="en_US")
            ._render_qweb_html("stock.action_report_delivery", move.picking_id.ids)
        )
        text = html_parser.fromstring(html).text_content()
        self.assertIn("PRINT-LOT", text)
        self.assertIn("3.75", text)

    def test_chained_packaging_unit_conversion(self):
        origin, target = self._pack_chain()
        larger = self.env["uom.uom"].create(
            {
                "name": "Box of ten",
                "relative_uom_id": self.uom_unit.id,
                "relative_factor": 10,
            }
        )
        target.packaging_uom_id = larger
        self._pack_reserve(origin)
        origin.product_packaging_quantity = 3
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertEqual(target.packaging_uom_id, larger)
        self.assertEqual(target.product_packaging_quantity, 1.5)

    def test_partial_backorder_ordered_packaging_totals(self):
        from odoo.addons.stock.models.stock_move_line import StockMoveLine

        move = self._pack_move()
        move.picking_type_id.reservation_method = "manual"
        line = self._pack_reserve(move)
        move.picking_type_id.automatic_done_packaging_calculation = False
        line.write({"quantity": 5, "product_packaging_quantity": 3.75})
        self._pack_finish(move)
        backorder = self.env["stock.picking"].search(
            [("backorder_id", "=", move.picking_id.id)]
        )
        self.assertEqual(len(backorder), 1)
        self.assertEqual(backorder.state, "confirmed")
        self.assertFalse(backorder.move_line_ids)
        native = next(
            iter(StockMoveLine._get_aggregated_product_quantities(line).values())
        )
        actual = next(iter(line._get_aggregated_product_quantities().values()))
        _logger.info(
            "PARTIAL_BACKORDER_TOTALS native_units=%s native_boxes=%s "
            "addon_units=%s addon_boxes=%s manual_actual=%s",
            native["qty_ordered"],
            native["packaging_qty_ordered"],
            actual["qty_ordered"],
            actual["packaging_qty_ordered"],
            actual["packaging_quantity"],
        )
        self.assertEqual(actual["qty_ordered"], 10)
        self.assertEqual(actual["packaging_quantity"], 3.75)
        self.assertEqual(actual["packaging_qty_ordered"], 2)

    def test_cleared_packaging_multiple_lines_report(self):
        move = self._pack_move(packaging=False)
        line = self._pack_reserve(move)
        line.quantity = 5
        line.copy({"quantity": 5})
        self.assertEqual(len(move.move_line_ids), 2)
        self._pack_finish(move)
        self.env.flush_all()
        move.invalidate_recordset(["packaging_uom_id", "has_packaging"])
        self.assertEqual(move.packaging_uom_id, self.product.uom_id)
        self.assertFalse(move.has_packaging)
        grouped = move.move_line_ids._get_aggregated_product_quantities()
        self.assertEqual(sum(row["quantity"] for row in grouped.values()), 10)
        self.assertEqual(move.product_packaging_quantity, 0)

    def test_packaging_selector_uses_product_units(self):
        from odoo.tools.safe_eval import safe_eval

        self.product.uom_ids = [Command.link(self.packaging.id)]
        move = self._pack_move()
        field = self.env["stock.move"].fields_get(["packaging_uom_id"])[
            "packaging_uom_id"
        ]
        domain = field.get("domain", [])
        if isinstance(domain, str):
            domain = safe_eval(domain, {"allowed_uom_ids": move.allowed_uom_ids.ids})
        choices = self.env["uom.uom"].search(domain)
        self.assertIn(self.packaging, choices)
        self.assertNotIn(self.env.ref("uom.product_uom_kgm"), choices)

    def test_different_packaging_moves_do_not_merge(self):
        first = self._pack_move()
        larger = self.env["uom.uom"].create(
            {
                "name": "Different merge packaging",
                "relative_uom_id": self.uom_unit.id,
                "relative_factor": 10,
            }
        )
        second = self.env["stock.move"].create(
            {
                "product_id": self.product.id,
                "product_uom": self.uom_unit.id,
                "product_uom_qty": 10,
                "packaging_uom_id": larger.id,
                "picking_id": first.picking_id.id,
                "location_id": first.location_id.id,
                "location_dest_id": first.location_dest_id.id,
            }
        )
        first.picking_id.action_confirm()
        self.assertEqual(len(first.picking_id.move_ids), 2)
        self.assertEqual(first.packaging_uom_qty, 2)
        self.assertEqual(second.packaging_uom_qty, 1)

    def test_reenable_automatic_keeps_completed_manual_history(self):
        move = self._pack_move()
        self._pack_reserve(move)
        operation = move.picking_type_id
        operation.automatic_done_packaging_calculation = False
        move.product_packaging_quantity = 3.75
        self._pack_finish(move)
        self.assertEqual(move.product_packaging_quantity, 3.75)
        operation.automatic_done_packaging_calculation = True
        self.env.flush_all()
        move.move_line_ids.invalidate_recordset(["product_packaging_quantity"])
        move.invalidate_recordset(["product_packaging_quantity"])
        self.assertEqual(move.product_packaging_quantity, 3.75)

    def test_equal_packaging_and_move_unit_report_keeps_manual_count(self):
        move = self._pack_move(2, product_uom=self.packaging.id)
        self._pack_reserve(move, quantity=10)
        move.picking_type_id.automatic_done_packaging_calculation = False
        move.product_packaging_quantity = 3.75
        self._pack_finish(move)
        self.assertEqual(move.quantity, 2)
        self.assertEqual(move.packaging_uom_id, move.product_uom)
        self.assertEqual(move.product_packaging_quantity, 3.75)
        reports = self.env["ir.actions.report"].with_context(lang="en_US")
        for report in ("stock.action_report_picking", "stock.action_report_delivery"):
            with self.subTest(report=report):
                rendered, _kind = reports._render_qweb_html(report, move.picking_id.ids)
                self.assertIn("3.75", html_parser.fromstring(rendered).text_content())

    def test_unpackaged_origin_keeps_destination_calculation(self):
        origin, target = self._pack_chain()
        origin.packaging_uom_id = False
        self._pack_reserve(origin)
        self.assertFalse(origin.has_packaging)
        self.assertEqual(origin.product_packaging_quantity, 0)
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertTrue(target.has_packaging)
        self.assertEqual(target.product_packaging_quantity, 2)

    def test_packaged_origin_does_not_set_unpacked_destination_count(self):
        origin, target = self._pack_chain()
        target.packaging_uom_id = False
        self._pack_reserve(origin)
        origin.product_packaging_quantity = 3.75
        self._pack_finish(origin)
        target.picking_id.action_assign()
        self.assertFalse(target.has_packaging)
        self.assertEqual(target.product_packaging_quantity, 0)

    def test_clear_packaging_with_nonbase_move_unit(self):
        larger = self.env["uom.uom"].create(
            {
                "name": "Clear nonbase box of ten",
                "relative_uom_id": self.uom_unit.id,
                "relative_factor": 10,
            }
        )
        self.product.uom_ids = [Command.link(larger.id)]
        move = self._pack_move(2, product_uom=self.packaging.id, packaging=larger)
        line = self._pack_reserve(move, quantity=10)
        self.assertEqual(line.product_packaging_quantity, 1)
        move.packaging_uom_id = False
        self.env.flush_all()
        move.invalidate_recordset(["packaging_uom_id", "has_packaging"])
        line.invalidate_recordset(["product_packaging_quantity"])
        self.assertFalse(move.has_packaging)
        self.assertEqual(move.packaging_uom_id, self.product.uom_id)
        self.assertEqual(line.product_packaging_quantity, 0)
        line.quantity = 1
        self.assertEqual(line.product_packaging_quantity, 0)
