# Copyright 2025 ForgeFlow S.L. (http://www.forgeflow.com)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl)

from ast import literal_eval

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    resupply_wh_push = fields.Boolean(
        string="Resupply from another Warehouse with Push Rules",
        help="Note that this will create new operation type for "
        "inter-warehouse deliveries.",
        default=False,
    )
    out_inter_wh_internal_type_id = fields.Many2one(
        comodel_name="stock.picking.type",
        string="Inter Warehouse (internal) Type",
        check_company=True,
        copy=False,
    )
    out_inter_wh_external_type_id = fields.Many2one(
        comodel_name="stock.picking.type",
        string="Inter Warehouse (external) Type",
        check_company=True,
        copy=False,
    )

    def _get_picking_type_create_values(self, max_sequence):
        values, max_sequence = super()._get_picking_type_create_values(max_sequence)
        values.update(
            {
                "out_inter_wh_internal_type_id": {
                    "name": self.env._("Delivery Orders (Inter Warehouse)"),
                    "code": "outgoing",
                    "use_create_lots": False,
                    "sequence": max_sequence + 2,
                    "sequence_code": "IW",
                    "print_label": True,
                    "company_id": self.company_id.id,
                },
                "out_inter_wh_external_type_id": {
                    "name": self.env._("Delivery Orders (Inter Warehouse - External)"),
                    "code": "outgoing",
                    "use_create_lots": False,
                    "sequence": max_sequence + 3,
                    "sequence_code": "IWE",
                    "print_label": True,
                    "company_id": self.company_id.id,
                },
            }
        )
        return values, max_sequence + 4

    def _get_sequence_values(self, name=False, code=False):
        values = super()._get_sequence_values(name=name, code=code)
        name = name if name else self.name
        code = code if code else self.code
        values.update(
            {
                "out_inter_wh_internal_type_id": {
                    "name": self.env._("%(name)s Sequence inter warehouse", name=name),
                    "prefix": code
                    + "/"
                    + (self.out_inter_wh_internal_type_id.sequence_code or "IW")
                    + "/",
                    "padding": 5,
                    "company_id": self.company_id.id,
                },
                "out_inter_wh_external_type_id": {
                    "name": self.env._(
                        "%(name)s Sequence inter warehouse (external)", name=name
                    ),
                    "prefix": code
                    + "/"
                    + (self.out_inter_wh_external_type_id.sequence_code or "IWE")
                    + "/",
                    "padding": 5,
                    "company_id": self.company_id.id,
                },
            }
        )
        return values

    def _update_name_and_code(self, new_name=False, new_code=False):
        result = super()._update_name_and_code(new_name, new_code)
        for warehouse in self:
            values = warehouse._get_sequence_values(name=new_name, code=new_code)
            # Match native stock's access for inventory managers updating sequences.
            if self.env.user.has_group("stock.group_stock_manager"):
                warehouse = warehouse.sudo()
            for field_name in (
                "out_inter_wh_internal_type_id",
                "out_inter_wh_external_type_id",
            ):
                warehouse[field_name].sequence_id.write(values[field_name])
        return result

    def _get_picking_type_update_values(self):
        values = super()._get_picking_type_update_values()
        input_loc, output_loc = self._get_input_output_locations(
            self.reception_steps, self.delivery_steps
        )
        internal_transit_location, external_transit_location = (
            self._get_transit_locations()
        )
        values.update(
            {
                "out_inter_wh_internal_type_id": {
                    "default_location_src_id": output_loc.id,
                    "default_location_dest_id": internal_transit_location.id,
                    "barcode": self.code.replace(" ", "").upper() + "IW",
                },
                "out_inter_wh_external_type_id": {
                    "default_location_src_id": output_loc.id,
                    "default_location_dest_id": external_transit_location.id,
                    "barcode": self.code.replace(" ", "").upper() + "IWE",
                },
            }
        )
        return values

    def _is_internal_inter_wh(self, supplier_wh):
        return supplier_wh.company_id == self.company_id

    def _get_active_push_resupply_rules(self):
        return self.env["stock.rule"].search(
            [
                ("active", "=", True),
                ("action", "=", "push"),
                ("route_id.active", "=", True),
                ("route_id.supplied_wh_id", "in", self.ids),
            ]
        )

    @api.constrains(
        "partner_id", "resupply_wh_ids", "resupply_wh_push", "active", "company_id"
    )
    def _check_push_resupply_address(self):
        for warehouse in self:
            active_push_rules = warehouse._get_active_push_resupply_rules()
            if not warehouse.active:
                if active_push_rules:
                    raise ValidationError(
                        self.env._(
                            "Restore warehouse %(warehouse)s before activating "
                            "its push resupply routes.",
                            warehouse=warehouse.display_name,
                        )
                    )
                continue
            if not active_push_rules and (
                not warehouse.resupply_wh_push
                or warehouse.company_id not in warehouse.resupply_wh_ids.company_id
            ):
                continue
            if not warehouse.partner_id:
                raise ValidationError(
                    self.env._(
                        "Address is required in warehouse %s to use "
                        "Inter-warehouse push routes generation.",
                        warehouse.name,
                    )
                )
            transit_location = warehouse._get_transit_locations()[0]
            if not transit_location:
                continue
            push_domain = f"[('partner_id', '=', {warehouse.partner_id.id})]"
            conflicting_rule = self.env["stock.rule"].search(
                [
                    ("active", "=", True),
                    ("action", "=", "push"),
                    ("location_src_id", "=", transit_location.id),
                    ("route_id.active", "=", True),
                    ("route_id.supplied_wh_id", "!=", warehouse.id),
                    "|",
                    ("push_domain", "=", push_domain),
                    (
                        "route_id.supplied_wh_id.partner_id",
                        "=",
                        warehouse.partner_id.id,
                    ),
                ],
                limit=1,
            )
            if conflicting_rule:
                raise ValidationError(
                    self.env._(
                        "Warehouses %(warehouse)s and %(other)s cannot use push "
                        "resupply with the same address. Assign a different "
                        "address to each receiving warehouse.",
                        warehouse=warehouse.display_name,
                        other=conflicting_rule.picking_type_id.warehouse_id.display_name,
                    )
                )

    def _check_pending_push_resupply_moves(self):
        rules = self.env["stock.rule"].with_context(active_test=False)
        for warehouse in self:
            # Pending deliveries keep their address while a route is archived.
            # Restoring it later must not lose or redirect the receiving move.
            push_rules = rules.search(
                [
                    ("action", "=", "push"),
                    ("route_id.supplied_wh_id", "=", warehouse.id),
                ]
            )
            if not push_rules:
                continue
            moves = (
                self.env["stock.move"]
                .with_context(active_test=False)
                .search(
                    [
                        ("state", "not in", ["done", "cancel"]),
                        ("company_id", "=", warehouse.company_id.id),
                        ("partner_id", "=", warehouse.partner_id.id),
                        (
                            "location_dest_id",
                            "child_of",
                            push_rules.location_src_id.ids,
                        ),
                    ]
                )
            )
            for move in moves:
                if move._skip_push():
                    continue
                packages = self.env["stock.package"].search(
                    [("id", "parent_of", move.move_line_ids.result_package_id.ids)]
                )
                values = {
                    "route_ids": move.route_ids | packages.package_type_id.route_ids,
                    "warehouse_id": (
                        move.warehouse_id
                        or move.picking_id.picking_type_id.warehouse_id
                    ),
                    "packaging_uom_id": move.packaging_uom_id,
                }
                # Consider restoring this receiver's rules only. Unrelated
                # archived rules must not mask its pending deliveries.
                rule_domain = [
                    "|",
                    ("active", "=", True),
                    ("id", "in", push_rules.ids),
                ]
                values["domain"] = rule_domain
                # Follow native push-rule selection, including its domain fallback.
                rule = rules._get_push_rule(
                    move.product_id, move.location_dest_id, values
                )
                excluded = []
                while (
                    rule
                    and rule.push_domain
                    and not move.filtered_domain(literal_eval(rule.push_domain))
                ):
                    excluded.append(rule.id)
                    values["domain"] = rule_domain + [("id", "not in", excluded)]
                    rule = rules._get_push_rule(
                        move.product_id, move.location_dest_id, values
                    )
                if rule in push_rules and (
                    not move.origin_returned_move_id
                    or move.origin_returned_move_id.location_dest_id
                    != rule.location_dest_id
                ):
                    raise ValidationError(
                        self.env._(
                            "Complete or cancel pending push resupply transfers "
                            "to warehouse %(warehouse)s before changing its address.",
                            warehouse=warehouse.display_name,
                        )
                    )

    def write(self, vals):
        if "partner_id" in vals:
            self.check_access("write")
            self.filtered(
                lambda warehouse: warehouse.partner_id.id != vals["partner_id"]
            )._check_pending_push_resupply_moves()
        routes_to_archive = self.env["stock.route"]
        if "active" in vals and not vals["active"]:
            routes_to_archive = self._get_active_push_resupply_rules().route_id
        if routes_to_archive:
            self.check_access("write")
            routes_to_archive.write({"active": False, "archived_with_warehouse": True})
        warehouses = self
        if vals.get("active"):
            archived_routes = (
                self.env["stock.route"]
                .with_context(active_test=False)
                .search(
                    [
                        ("active", "=", False),
                        ("supplier_wh_id", "!=", False),
                        ("rule_ids.action", "=", "push"),
                        "|",
                        ("supplied_wh_id", "in", self.ids),
                        ("warehouse_ids", "in", self.ids),
                    ]
                )
            )
            if archived_routes:
                # Native restoration must not briefly activate obsolete push routes.
                warehouses = self.with_context(
                    _warehouse_restore_archived_route_ids=archived_routes.ids
                )
        result = super(StockWarehouse, warehouses).write(vals)
        if vals.get("active"):
            for warehouse in self:
                marked_routes = (
                    self.env["stock.route"]
                    .with_context(active_test=False)
                    .search(
                        [
                            ("supplied_wh_id", "=", warehouse.id),
                            ("archived_with_warehouse", "=", True),
                        ]
                    )
                )
                restored_routes = marked_routes.filtered_domain(
                    [("supplier_wh_id", "in", warehouse.resupply_wh_ids.ids)]
                )
                restored_routes.write(
                    {"active": True, "archived_with_warehouse": False}
                )
                (marked_routes - restored_routes).write(
                    {"archived_with_warehouse": False}
                )
        if any(
            name in vals
            for name in ("partner_id", "resupply_wh_ids", "resupply_wh_push", "active")
        ):
            self._check_push_resupply_address()
            self._update_push_resupply_rule_addresses()
        return result

    def _update_push_resupply_rule_addresses(self):
        active_push_rules = self._get_active_push_resupply_rules()
        for route in active_push_rules.route_id:
            warehouse = route.supplied_wh_id
            if not warehouse.active:
                continue
            push_domain = f"[('partner_id', '=', {warehouse.partner_id.id})]"
            active_push_rules.filtered_domain(
                [("route_id", "=", route.id), ("push_domain", "!=", push_domain)]
            ).write({"push_domain": push_domain})
            self.env["stock.rule"].search(
                [
                    ("active", "=", True),
                    ("route_id", "=", route.id),
                    ("action", "=", "pull"),
                    ("picking_type_id.code", "=", "outgoing"),
                    ("partner_address_id", "!=", warehouse.partner_id.id),
                ]
            ).write({"partner_address_id": warehouse.partner_id.id})

    def create_resupply_routes(self, supplier_warehouses):
        if not self.resupply_wh_push:
            return super().create_resupply_routes(supplier_warehouses)
        self._check_push_resupply_address()
        if not self.partner_id:
            raise ValidationError(
                self.env._(
                    "Address is required in warehouse %s to use "
                    "Inter-warehouse push routes generation.",
                    self.name,
                )
            )
        # For now, it is still not possible to use push for inter-warehouses
        # between 2 companies, because we cannot create a stock rule with
        # locations of different companies.
        same_company_whs = supplier_warehouses.filtered(
            lambda wh: wh.company_id == self.company_id
        )
        res = super().create_resupply_routes(supplier_warehouses - same_company_whs)
        Route = self.env["stock.route"]
        Rule = self.env["stock.rule"]
        internal_transit_location, external_transit_location = (
            self._get_transit_locations()
        )
        for supplier_wh in same_company_whs:
            transit_location = (
                internal_transit_location
                if self._is_internal_inter_wh(supplier_wh)
                else external_transit_location
            )
            if (
                not supplier_wh.out_inter_wh_internal_type_id
                or not supplier_wh.out_inter_wh_external_type_id
            ):
                new_vals = supplier_wh._create_or_update_sequences_and_picking_types()
                supplier_wh.write(new_vals)
            supplier_wh_picking_type = (
                supplier_wh.out_inter_wh_internal_type_id
                if self._is_internal_inter_wh(supplier_wh)
                else supplier_wh.out_inter_wh_external_type_id
            )
            if not transit_location:
                continue
            push_domain = f"[('partner_id', '=', {self.partner_id.id})]"
            transit_location.active = True
            output_location = (
                supplier_wh.lot_stock_id
                if supplier_wh.delivery_steps == "ship_only"
                else supplier_wh.wh_output_stock_loc_id
            )

            inter_wh_route = Route.create(
                self._get_inter_warehouse_route_values(supplier_wh)
            )
            rules_list = supplier_wh._get_supply_pull_rules_values(
                [
                    self.Routing(
                        output_location,
                        self.lot_stock_id,
                        supplier_wh_picking_type,
                        "pull",
                    )
                ],
                values={
                    "route_id": inter_wh_route.id,
                    "location_dest_from_rule": False,
                    "warehouse_id": self.id,
                    "partner_address_id": self.partner_id.id,
                },
            )
            if supplier_wh.delivery_steps != "ship_only":
                # Replenish from Output location
                # we need to force warehouse_id to null to overcome the fact that we
                # cannot propagate to a different warehouse when procuring from a
                # location already in a defined warehouse (i.e. the WH/output
                # location).
                # https://github.com/odoo/odoo/blob/581e04c4fa9dd84a669ea48154c0def81e9c7311/addons/stock/models/stock_move.py#L1651
                rules_list += supplier_wh._get_supply_pull_rules_values(
                    [
                        self.Routing(
                            supplier_wh.lot_stock_id,
                            output_location,
                            supplier_wh.pick_type_id,
                            "pull",
                        )
                    ],
                    values={
                        "route_id": inter_wh_route.id,
                        "warehouse_id": False,
                        "location_dest_from_rule": True,
                    },
                )
            rules_list += self._get_rule_values(
                [
                    self.Routing(
                        transit_location, self.lot_stock_id, self.in_type_id, "push"
                    )
                ],
                values={
                    "warehouse_id": False,
                    "route_id": inter_wh_route.id,
                    "push_domain": push_domain,
                },
            )
            for rule_vals in rules_list:
                Rule.create(rule_vals)
        return res

    def action_recreate_resupply_routes(self):
        for rec in self:
            old_route_assigments = {}
            for old_route in rec.resupply_route_ids:
                old_route_assigments[old_route.supplier_wh_id] = {
                    "product_ids": old_route.product_ids.ids,
                    "categ_ids": old_route.categ_ids.ids,
                    "warehouse_ids": old_route.warehouse_ids.ids,
                }
                old_route.active = False
                old_route.rule_ids.write({"active": False})
                old_route.name = (
                    f"{old_route.name} - Deprecated on {fields.Date.today()}"
                )
            rec.resupply_route_ids = [Command.clear()]
            rec.create_resupply_routes(rec.resupply_wh_ids)
            # reassign old route assignments:
            for new_route in rec.resupply_route_ids:
                old_assignment = old_route_assigments.get(new_route.supplier_wh_id)
                if old_assignment:
                    new_route.write(old_assignment)
        return True
