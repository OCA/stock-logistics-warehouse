# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    stock_purchase_uom_id = fields.Many2one(
        "uom.uom",
        string="Stock Purchase Unit",
        help="Unit used for stock moves when Use Purchase UoM is enabled on the "
        "operation type. Leave empty to use the normal stock unit. "
        "This setting does not change purchase orders or vendor units.",
    )
