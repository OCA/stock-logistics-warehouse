- Go to *Inventory \> Configuration \> Settings* and in *Warehouse* section, enable
  **Multi-Step Routes** option
- Go to *Inventory \> Configuration \> Warehouse Management \> Warehouses* and open your warehouse
- Configure *Outgoing Shipments* with two or three steps
- Enable the option **Outgoing Pull Rules**

With such option enabled, a delivery procurement will generate all the
chained transfers, starting from the outgoing one.

Before enabling this option, complete or cancel pending picking and packing
transfers that still need their next transfer to be created. Otherwise Odoo
blocks the change and keeps the existing delivery rules so those transfers
can finish safely. Deliveries that already have their downstream transfer
chain do not prevent enabling the option.
