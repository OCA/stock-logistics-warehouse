from odoo import api, fields, models


class StockLocation(models.Model):
    _inherit = "stock.location"

    first_level_location_id = fields.Many2one(
        "stock.location",
        compute="_compute_first_level_location",
        store=True,
        index=True,
        recursive=True,
    )

    @api.depends("warehouse_id.lot_stock_id", "location_id.first_level_location_id")
    def _compute_first_level_location(self):
        for location in self:
            if not (location.warehouse_id and location.location_id):
                location.first_level_location_id = False
                continue
            warehouse_stock_location = location.warehouse_id.lot_stock_id
            if location.location_id == warehouse_stock_location:
                location.first_level_location_id = location
            else:
                location.first_level_location_id = (
                    location.location_id.first_level_location_id
                )
