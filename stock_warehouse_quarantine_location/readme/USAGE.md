The quarantine location of a warehouse is shown on the Technical Information
tab of the warehouse (Inventory > Configuration > Warehouses, in debug mode),
next to the quality control location. Like the other warehouse locations, it
is read only.

Move goods to the quarantine location to hold them aside, and back to the
stock location to release them.

Modules exchanging stock with a third party can map the goods it holds aside
to this location through the `wh_quarantine_stock_loc_id` field of the
warehouse.
