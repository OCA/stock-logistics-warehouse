Enable Units of Measure and set **Stock Purchase Unit** on the product.
Enable **Use Purchase UoM** on the desired inventory operation type and
select its rounding method.

Odoo 19 removed the global product purchase unit (`uom_po_id`). This module
uses the explicit Stock Purchase Unit for inventory operations instead.
It does not select a vendor automatically or change purchase-order units.
When no Stock Purchase Unit is configured, the normal stock unit is used.

Changing a draft transfer's operation type converts its demand when the unit
changes. Backorder reassignment preserves the existing unit and quantity.
Switching between disabled operation types preserves a manually selected unit.
Completed movements and native splits keep their original units,
including when the product's Stock Purchase Unit has subsequently changed.
This also applies to Reception Report allocation and unassignment.
An empty rounding method imported through the ORM uses Closest rounding.
