1. With multi-warehouses and advances routes enabled, navigate to any warehouse.
2. Select some warehouse in the *Resupply from* field.
3. Mark the new option *Resupply from another Warehouse with Push Rules*.
4. Click *Regenerate inter warehouse routes*.

Receiving warehouses using push resupply through the same transit location must
have different addresses. Odoo gives new warehouses the company address by
default, so select a separate address for each receiving warehouse before
generating its push routes. The module rejects conflicting active push routes
instead of sending a receipt to the wrong warehouse. Standard pull resupply is
not affected.

The same check applies when changing warehouse addresses, enabling push resupply,
or restoring a warehouse's resupply connection. Disabled rules and archived routes
do not create an address conflict.

Changing a receiving warehouse's address updates its active push and delivery
rules. Restored resupply connections also use the warehouse's current address.
An address cannot be cleared while push resupply is configured or active.
Complete or cancel pending transfers that will use the receiving warehouse's push
rules before changing its address. This also applies while the warehouse, route,
or push rule is archived, so restoring it cannot lose or redirect a pending
receipt. Existing receipt chains and unrelated transfers do not prevent the
change.
Restoring a route or rule directly also checks for conflicting push addresses.

Archiving a receiving warehouse archives its active push resupply routes.
Restoring the warehouse restores those routes with its current address and keeps
their product assignments. Routes that were already archived or deprecated stay
archived. Push rules cannot be activated while their receiving warehouse is
archived.

If you already had a previous route to resupply from another warehouse, it has been
now archived and substituted by the new one. The new route is automatically assigned
to the same products, product categories and warehouses as the previous one was.

Also, note that this will create next inter-warehouse deliveries using a new operation type
dedicated inter-warehouse deliveries (internal or external depending on the company of
the destination warehouse).
