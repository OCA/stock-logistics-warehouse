from psycopg2.extras import Json

from odoo.tools import sql


def pre_init_hook(env):
    """Initialize actual packaging counts using native packaging units."""
    for move in env["stock.move"].search([("packaging_uom_id", "=", False)]):
        move.packaging_uom_id = move.product_id.uom_id
    if sql.column_exists(env.cr, "stock_move_line", "product_packaging_quantity"):
        return
    sml_data = [
        {
            "id": line.id,
            "product_packaging_qty": line.product_uom_id._compute_quantity(
                line.quantity, line.move_id.packaging_uom_id, round=False
            )
            if line.move_id.packaging_uom_id != line.product_id.uom_id
            else 0,
        }
        for line in env["stock.move.line"].search(
            [("move_id.packaging_uom_id", "!=", False)]
        )
    ]
    # Create unexisting column
    env.cr.execute(
        "ALTER TABLE stock_move_line ADD COLUMN IF NOT EXISTS "
        "product_packaging_quantity FLOAT DEFAULT 0.0"
    )
    # Fill column with readed data to avoid recomputing it
    env.cr.execute(
        """
        UPDATE stock_move_line
        SET product_packaging_quantity = data.product_packaging_qty
        FROM json_to_recordset(%s) AS data (
            id INT,
            product_packaging_qty FLOAT
        )
        WHERE stock_move_line.id = data.id;
        """,
        (Json(sml_data),),
    )
