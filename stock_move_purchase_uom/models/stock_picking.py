# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    purchase_uom_previous_type_id = fields.Many2one(
        "stock.picking.type", store=False, readonly=True, copy=False
    )

    @api.onchange("picking_type_id")
    def _onchange_purchase_uom_picking_type(self):
        for picking in self:
            if picking.state != "draft" or not picking.picking_type_id:
                continue
            previous = (
                picking.purchase_uom_previous_type_id or picking._origin.picking_type_id
            )
            if previous != picking.picking_type_id and (
                previous.use_purchase_uom or picking.picking_type_id.use_purchase_uom
            ):
                moves = picking.move_ids.filtered(
                    lambda move: not move.origin_returned_move_id
                    and move.product_id.stock_purchase_uom_id
                )
                moves.picking_type_id = picking.picking_type_id
                moves._apply_purchase_uom_picking_type()
            # Keep the last valid selection across unsaved UI changes; never
            # store this form-only marker or alter units on partner edits.
            picking.purchase_uom_previous_type_id = picking.picking_type_id
