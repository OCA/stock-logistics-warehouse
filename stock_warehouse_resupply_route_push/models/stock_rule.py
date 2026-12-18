# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

from odoo import api, models


class StockRule(models.Model):
    _inherit = "stock.rule"

    def write(self, vals):
        archived_route_ids = self.env.context.get(
            "_warehouse_restore_archived_route_ids"
        )
        if vals.get("active") and archived_route_ids:
            archived_rules = self.filtered_domain(
                [("route_id", "in", archived_route_ids)]
            )
            if archived_rules:
                super(StockRule, archived_rules).write({**vals, "active": False})
                self -= archived_rules
        result = super().write(vals)
        if vals.get("active"):
            self.route_id.supplied_wh_id._update_push_resupply_rule_addresses()
        return result

    @api.constrains("active", "action", "location_src_id", "route_id", "push_domain")
    def _check_push_resupply_address(self):
        self.filtered(
            lambda rule: rule.active and rule.action == "push" and rule.route_id.active
        ).route_id.supplied_wh_id._check_push_resupply_address()
