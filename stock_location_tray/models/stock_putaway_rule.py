# Copyright 2026 Validatus
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models
from odoo.fields import Domain


class StockPutawayRule(models.Model):
    _inherit = "stock.putaway.rule"

    def _get_last_used_search_domain(self, product):
        domain = super()._get_last_used_search_domain(product)
        retired = (
            self.env["stock.location"]
            .with_context(active_test=False)
            .search(
                [
                    ("id", "child_of", self.location_out_id.id),
                    ("tray_cell_retired", "=", True),
                ]
            )
        )
        return domain & ~Domain("location_dest_id", "child_of", retired.ids)
