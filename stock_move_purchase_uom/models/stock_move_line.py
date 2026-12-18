# Copyright 2024 ForgeFlow S.L. (https://www.forgeflow.com)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import api, models


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    @api.depends(
        "move_id.product_uom", "product_id.uom_id", "picking_id.picking_type_id"
    )
    def _compute_product_uom_id(self):
        # Odoo 19 computes this field instead of assigning it in an onchange.
        without_unit = self.filtered(lambda line: not line.product_uom_id)
        result = super()._compute_product_uom_id()
        for line in without_unit:
            if (
                not line.move_id
                and line.picking_type_id.use_purchase_uom
                and line.product_id.stock_purchase_uom_id
            ):
                line.product_uom_id = line.product_id.stock_purchase_uom_id
        return result

    @api.depends(
        "product_id.stock_purchase_uom_id",
        "picking_id.picking_type_id.use_purchase_uom",
    )
    def _compute_allowed_uom_ids(self):
        result = super()._compute_allowed_uom_ids()
        for line in self:
            if line.picking_type_id.use_purchase_uom:
                line.allowed_uom_ids |= line.product_id.stock_purchase_uom_id
        return result
