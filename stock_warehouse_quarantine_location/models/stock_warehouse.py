# Copyright 2026 Camptocamp SA
# @author Hadrien Huvelle <hadrien.huvelle@camptocamp.com>
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl)

from odoo import fields, models


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    wh_quarantine_stock_loc_id = fields.Many2one(
        comodel_name="stock.location",
        string="Quarantine Location",
        domain=[("usage", "=", "internal")],
        check_company=True,
        help="Warehouse location holding the goods in quarantine.",
    )

    def _get_locations_values(self, vals, code=False):
        # OVERRIDE: create the quarantine location with the other warehouse
        # locations.
        locations = super()._get_locations_values(vals, code=code)
        company_id = vals.get(
            "company_id", self.default_get(["company_id"])["company_id"]
        )
        code = vals.get("code") or code or ""
        code = code.replace(" ", "").upper()
        locations["wh_quarantine_stock_loc_id"] = {
            "name": self.env._("Quarantine"),
            "active": True,
            "usage": "internal",
            "barcode": self._valid_barcode(code + "QUAR", company_id),
        }
        return locations
