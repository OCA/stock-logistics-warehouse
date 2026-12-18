# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

from odoo import api, fields, models


class StockRoute(models.Model):
    _inherit = "stock.route"

    archived_with_warehouse = fields.Boolean(
        string="Archived with Receiving Warehouse", copy=False
    )

    def write(self, vals):
        archived_route_ids = self.env.context.get(
            "_warehouse_restore_archived_route_ids"
        )
        if vals.get("active") and archived_route_ids:
            archived_routes = self.filtered_domain([("id", "in", archived_route_ids)])
            if archived_routes:
                super(StockRoute, archived_routes).write({**vals, "active": False})
                self -= archived_routes
        result = super().write(vals)
        if vals.get("active"):
            self.supplied_wh_id._update_push_resupply_rule_addresses()
        return result

    @api.constrains("active")
    def _check_push_resupply_address(self):
        self.filtered("active").supplied_wh_id._check_push_resupply_address()
