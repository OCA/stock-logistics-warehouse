# Copyright 2024 ForgeFlow S.L. (https://www.forgeflow.com)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = "stock.move"

    purchase_uom_preserve_unit = fields.Boolean(store=False, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        # A quantity without an explicit unit is expressed in the normal stock
        # unit. Preserve that input unit before Odoo 19 precomputes the default.
        vals_list = [dict(vals) for vals in vals_list]
        preserve_units = [
            vals.pop("purchase_uom_preserve_unit", False) for vals in vals_list
        ]
        defaults = self.default_get(["product_id", "product_uom", "product_uom_qty"])
        for vals in vals_list:
            product_id = vals.get("product_id", defaults.get("product_id"))
            if product_id and "product_uom" not in vals:
                vals["product_uom"] = defaults.get("product_uom") or (
                    self.env["product.product"].browse(product_id).uom_id.id
                )
        input_quantities = [
            vals.get("product_uom_qty", defaults.get("product_uom_qty"))
            for vals in vals_list
        ]
        moves = super().create(vals_list)
        for move, input_quantity, preserve_unit in zip(
            moves, input_quantities, preserve_units, strict=True
        ):
            purchase_uom = move.product_id.stock_purchase_uom_id
            if (
                move.product_id
                and move.picking_type_id
                and move.picking_type_id.use_purchase_uom
                and purchase_uom
                and not move.origin_returned_move_id
                and move.state not in ("done", "cancel")
                and not preserve_unit
            ):
                updated_product_uom_qty = move.product_uom._compute_quantity(
                    # Preserve the input before the ORM rounds it to the
                    # Odoo 19 global Product Unit precision (also for UP).
                    float(input_quantity or 0.0)
                    if input_quantity is not None
                    else move.product_uom_qty,
                    purchase_uom,
                    rounding_method=move.picking_type_id.purchase_uom_rounding_method
                    or "HALF-UP",
                )
                move.with_context(do_not_unreserve=True).write(
                    {
                        "product_uom": purchase_uom.id,
                        "product_uom_qty": updated_product_uom_qty,
                    }
                )
        return moves

    @api.depends("product_id")
    def _compute_product_uom(self):
        result = super()._compute_product_uom()
        for move in self:
            if (
                move.picking_type_id.use_purchase_uom
                and move.product_id.stock_purchase_uom_id
                and not move.origin_returned_move_id
            ):
                move.product_uom = move.product_id.stock_purchase_uom_id
        return result

    def _apply_purchase_uom_picking_type(self):
        # A UI operation-type change may suggest another unit. Do not make it
        # a stored compute dependency: backorder reassignment must keep units.
        for move in self:
            if (
                not move.origin_returned_move_id
                and move.product_id.stock_purchase_uom_id
            ):
                previous_unit = move.product_uom
                previous_quantity = move.product_uom_qty
                move._compute_product_uom()
                if previous_unit and previous_unit != move.product_uom:
                    move.product_uom_qty = previous_unit._compute_quantity(
                        previous_quantity,
                        move.product_uom,
                        rounding_method=(
                            (
                                move.picking_type_id.purchase_uom_rounding_method
                                or "HALF-UP"
                            )
                            if move.picking_type_id.use_purchase_uom
                            else "HALF-UP"
                        ),
                    )

    def _split(self, qty, restrict_partner_id=False):
        # Native split logic may intentionally keep the old unit or fall back
        # to stock units for precision. Do not apply a new default to a split.
        values = super()._split(qty, restrict_partner_id=restrict_partner_id)
        for vals in values:
            # A declared, nonstored field also works when split values are
            # passed through parent precomputation in Command.create.
            vals["purchase_uom_preserve_unit"] = True
        return values

    @api.depends("product_id.stock_purchase_uom_id", "picking_type_id.use_purchase_uom")
    def _compute_allowed_uom_ids(self):
        result = super()._compute_allowed_uom_ids()
        for move in self:
            if move.picking_type_id.use_purchase_uom:
                move.allowed_uom_ids |= move.product_id.stock_purchase_uom_id
        return result
