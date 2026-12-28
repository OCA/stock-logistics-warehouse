# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import models


class StockInventoryWarning(models.TransientModel):
    _inherit = "stock.inventory.warning"

    def action_set(self):
        if self.env.context.get("inventory_count_to_zero"):
            return self.quant_ids.filtered(
                lambda quant: not quant.inventory_quantity_set
            ).action_set_inventory_quantity_recount_to_zero()
        return super().action_set()
