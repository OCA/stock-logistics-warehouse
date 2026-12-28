Configure the product’s additional **Packagings** units before selecting them on a transfer. The selector uses the same product-specific units as native Odoo 19.

Enable **Automatically Calculate Done Packaging Quantity** on the operation type to calculate counts when lines are created or their quantity or unit changes. Changing this setting alone does not rewrite existing counts, including completed manual history. Disable it to enter actual counts independently of stock quantities.

Clearing the packaging selector restores the product’s base unit without changing the movement unit. The product’s base unit represents no additional packaging and has no separate actual package count. Movements with different packaging selections stay separate when confirmed.
