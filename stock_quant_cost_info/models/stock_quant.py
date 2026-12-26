# Copyright 2019 Tecnativa - Ernesto Tejeda
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class StockQuant(models.Model):
    _inherit = "stock.quant"

    adjustment_currency_id = fields.Many2one(
        comodel_name="res.currency", string="Currency", related="company_id.currency_id"
    )
    adjustment_cost = fields.Monetary(
        help="(Real Quantity - Theoretical Quantity) multiplied by the Product Cost",
        compute="_compute_adjustment_cost",
        currency_field="adjustment_currency_id",
        store=True,
    )

    @api.depends("inventory_diff_quantity", "product_id.standard_price", "company_id")
    def _compute_adjustment_cost(self):
        for record in self:
            record = record.with_company(record.company_id)
            record.adjustment_cost = False
            if record.inventory_diff_quantity:
                record.adjustment_cost = (
                    record.inventory_diff_quantity * record.product_id.standard_price
                )
