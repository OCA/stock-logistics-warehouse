from odoo import fields, models


class StockQuant(models.Model):
    _inherit = "stock.quant"

    first_level_location_id = fields.Many2one(
        "stock.location", related="location_id.first_level_location_id"
    )
