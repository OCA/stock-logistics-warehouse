# Copyright 2023 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class StockRequestCount(models.TransientModel):
    _inherit = "stock.request.count"
    set_count = fields.Selection(
        selection=[("empty", "Leave Empty"), ("zero", "Set to zero")],
        default="empty",
        string="Count",
    )

    def action_request_count(self):
        for request in self.filtered(lambda wizard: wizard.set_count == "zero"):
            request._get_quants_to_count().filtered(
                lambda quant: not quant.inventory_quantity_set
            ).action_set_inventory_quantity_recount_to_zero()
        return super().action_request_count()
