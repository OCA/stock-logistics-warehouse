# Copyright 2026 Camptocamp SA
# @author Akim Juillerat <akim.juillerat@camptocamp.com>
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import models

STOCK_TYPE_QUARANTINE = "quarantine"


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    def _get_stock_types(self):
        # OVERRIDE: the quarantine stock type is the warehouse quarantine location
        res = super()._get_stock_types()
        res[STOCK_TYPE_QUARANTINE] = {
            "wh_location_field": "wh_quarantine_stock_loc_id",
            "missing_message": self.env._(
                "No Quarantine Location is set on warehouse %(warehouse)s",
                warehouse=self.display_name,
            ),
        }
        return res
