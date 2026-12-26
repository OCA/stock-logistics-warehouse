# Copyright 2026 Validatus
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, models


class StockMove(models.Model):
    _inherit = "stock.move"

    @api.constrains("location_id", "location_dest_id", "location_final_id")
    def _check_retired_tray_locations(self):
        locations = self.location_id | self.location_dest_id | self.location_final_id
        locations._check_not_retired_tray_cell()
