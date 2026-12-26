# Copyright 2024 Moduon Team S.L.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from collections import defaultdict

from odoo import api, fields, models


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    packaging_uom_id = fields.Many2one(
        related="move_id.packaging_uom_id",
        readonly=True,
    )
    has_packaging = fields.Boolean(related="move_id.has_packaging")
    packaging_uom_qty = fields.Float(
        string="Reserved Packaging Quantity", compute="_compute_packaging_uom_qty"
    )
    product_packaging_quantity = fields.Float(
        string="Done Packaging Quantity",
        compute="_compute_product_packaging_quantity",
        store=True,
        readonly=False,
        help="Quantity done in Product Packaging",
    )

    @api.depends("packaging_uom_id", "product_uom_id", "quantity")
    def _compute_packaging_uom_qty(self):
        for line in self:
            line.packaging_uom_qty = (
                line.product_uom_id._compute_quantity(
                    line.quantity, line.packaging_uom_id, round=False
                )
                if line.packaging_uom_id
                else 0
            )

    @api.depends(
        "picking_type_id",
        "packaging_uom_id",
        "has_packaging",
        "product_uom_id",
        "quantity",
    )
    def _compute_product_packaging_quantity(self):
        """Set product_packaging_quantity automatically."""
        without_packaging = self.filtered(lambda line: not line.has_packaging)
        without_packaging.product_packaging_quantity = 0
        auto_fill_ppq = (self - without_packaging).filtered_domain(
            [
                ("picking_type_id.automatic_done_packaging_calculation", "=", True),
            ]
        )
        auto_fill_ppq.product_packaging_quantity = 0
        for line in auto_fill_ppq:
            if not line.packaging_uom_id:
                continue
            line.product_packaging_quantity = line.product_uom_id._compute_quantity(
                line.quantity, line.packaging_uom_id, round=False
            )

    def _get_aggregated_product_quantities(self, **kwargs):
        result = super()._get_aggregated_product_quantities(**kwargs)
        counts = defaultdict(float)
        following_quantities = defaultdict(float)
        for line in self:
            if not line.has_packaging or (
                kwargs.get("except_package") and line.result_package_id
            ):
                continue
            properties = self._get_aggregated_properties(move_line=line)
            key = properties["line_key"]
            if key in counts:
                following_quantities[key] += line.product_uom_id._compute_quantity(
                    line.quantity, properties["product_uom"]
                )
            counts[key] += line.product_packaging_quantity
        for key, quantity in counts.items():
            if key in result:
                packaging = result[key]["packaging_uom_id"]
                result[key]["packaging_quantity"] = (
                    packaging.round(quantity) if packaging else quantity
                )
        if not kwargs.get("strict"):
            empty_quantities = defaultdict(float)
            backorders = self.picking_id.backorder_ids
            while backorders:
                for move in backorders.move_ids.filtered(
                    lambda move: move.state in ("confirmed", "cancel")
                    and not move.move_line_ids
                    and move.product_uom_qty
                ):
                    key = self._get_aggregated_properties(move=move)["line_key"]
                    if key not in result:
                        key = next(
                            (name for name in result if name.startswith(key)), None
                        )
                    if key not in counts:
                        continue
                    empty_quantities[key] += move.product_uom.round(
                        move.product_uom_qty
                    )
                backorders = backorders.backorder_ids
            for key, empty_quantity in empty_quantities.items():
                values = result[key]
                unit = values["product_uom"]
                packaging = values["packaging_uom_id"]
                first_ordered = unit.round(
                    values["qty_ordered"] - following_quantities[key]
                )
                # Correct the first contribution; preserve native per-line rounding.
                delta = unit._compute_quantity(
                    first_ordered, packaging
                ) - unit._compute_quantity(
                    unit.round(first_ordered - empty_quantity), packaging
                )
                values["packaging_qty_ordered"] = packaging.round(
                    values["packaging_qty_ordered"] + delta
                )
        return result
