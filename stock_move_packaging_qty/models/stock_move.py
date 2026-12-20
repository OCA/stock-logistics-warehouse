# Copyright 2020 Camptocamp SA
# Copyright 2021 ForgeFlow, S.L.
# Copyright 2024 Moduon Team S.L.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import api, exceptions, fields, models

_PACKAGING_COMPLETION = object()


class StockMove(models.Model):
    _inherit = "stock.move"

    packaging_uom_id = fields.Many2one(
        readonly=False,
        inverse="_inverse_packaging_uom_id",
        domain="[('id', 'in', allowed_uom_ids)]",
    )
    has_packaging = fields.Boolean(compute="_compute_has_packaging")
    product_packaging_quantity = fields.Float(
        string="Done Packaging Quantity",
        compute="_compute_product_packaging_quantity",
        inverse="_inverse_product_packaging_quantity",
    )

    @api.depends("packaging_uom_id", "product_id.uom_id")
    def _compute_has_packaging(self):
        for move in self:
            move.has_packaging = bool(
                move.packaging_uom_id
                and move.packaging_uom_id != move.product_id.uom_id
            )

    def _inverse_packaging_uom_id(self):
        for move in self:
            if not move.packaging_uom_id:
                move.packaging_uom_id = move.product_id.uom_id
                move.move_line_ids.product_packaging_quantity = 0
                move.modified(["packaging_uom_id"])

    def _prepare_merge_moves_distinct_fields(self):
        return super()._prepare_merge_moves_distinct_fields() + ["packaging_uom_id"]

    @api.depends("move_line_ids.product_packaging_quantity")
    def _compute_product_packaging_quantity(self):
        for move in self:
            move.product_packaging_quantity = sum(
                move.move_line_ids.mapped("product_packaging_quantity")
            )

    def _inverse_product_packaging_quantity(self):
        for move in self:
            if not move.move_line_ids:
                continue
            if len(move.move_line_ids) != 1:
                raise exceptions.UserError(
                    self.env._(
                        "There are %d move lines involved. "
                        "Please set their product packaging done qty directly.",
                        len(move.move_line_ids),
                    )
                )
            move.move_line_ids.product_packaging_quantity = (
                move.product_packaging_quantity
            )

    def _action_done(self, cancel_backorder=False):
        exhausted = []
        for destination in self.filtered("has_packaging").move_dest_ids.filtered(
            "has_packaging"
        ):
            origins = destination.move_orig_ids
            siblings = origins.move_dest_ids
            if siblings.move_orig_ids - origins or any(
                move.product_id != destination.product_id
                or move.company_id != destination.company_id
                for move in origins | siblings
            ):
                continue
            consumed = defaultdict(float)
            for line in (
                (siblings - destination)
                .filtered(lambda move: move.state == "done")
                .move_line_ids
            ):
                key = (
                    line.location_id,
                    line.lot_id,
                    line.package_id,
                    line.owner_id,
                )
                consumed[key] += line.product_uom_id._compute_quantity(
                    line.quantity, line.product_id.uom_id
                )
            for key, quantity in destination._get_available_move_lines_in().items():
                if destination.product_id.uom_id.compare(quantity, consumed[key]) == 0:
                    exhausted.append((destination.id, *(record.id for record in key)))
        # Attribute a fresh batch only when earlier linked stock was exhausted.
        completion = (_PACKAGING_COMPLETION, tuple(self.ids), tuple(exhausted))
        result = super(
            StockMove, self.with_context(_packaging_completion=completion)
        )._action_done(cancel_backorder=cancel_backorder)
        return result.with_env(self.env)

    def _action_assign(self, force_qty=False):
        """Set the packaging quantity when assigning."""
        existing = {
            line.id: (line.quantity_product_uom, line.packaging_uom_id.id)
            for line in self.move_line_ids
        }
        res = super()._action_assign(force_qty=force_qty)
        moves_to_assign = self
        move_lines_origin = self.env["stock.move.line"]._read_group(
            [
                (
                    "move_id",
                    "in",
                    moves_to_assign.move_orig_ids.filtered("has_packaging").ids,
                ),
                # Native chained availability only includes completed origins.
                ("move_id.state", "=", "done"),
                ("move_id.packaging_uom_id", "!=", False),
            ],
            ["move_id", "location_dest_id", "lot_id", "result_package_id", "owner_id"],
            ["quantity_product_uom:sum", "product_packaging_quantity:sum"],
        )
        origins = {
            (move.id, location.id, lot.id, package.id, owner.id): (
                quantity,
                packaging_quantity,
            )
            for (
                move,
                location,
                lot,
                package,
                owner,
                quantity,
                packaging_quantity,
            ) in move_lines_origin
        }
        completion = self.env.context.get("_packaging_completion")
        if not (
            isinstance(completion, tuple)
            and len(completion) == 3
            and completion[0] is _PACKAGING_COMPLETION
        ):
            completion = (None, (), ())
        for line in moves_to_assign.move_line_ids.filtered("has_packaging"):
            # Availability checks must preserve an operator's count on unchanged lines.
            if existing.get(line.id) == (
                line.quantity_product_uom,
                line.packaging_uom_id.id,
            ):
                continue
            quantity = packaging_quantity = 0
            fresh_quantity = fresh_packaging = 0
            found = False
            for origin in line.move_id.move_orig_ids:
                if origin.product_id != line.product_id:
                    continue
                values = origins.get(
                    (
                        origin.id,
                        line.location_id.id,
                        line.lot_id.id,
                        line.package_id.id,
                        line.owner_id.id,
                    )
                )
                if values is None:
                    continue
                found = True
                quantity += values[0]
                converted = origin.packaging_uom_id._compute_quantity(
                    values[1], line.packaging_uom_id, round=False
                )
                packaging_quantity += converted
                if origin.id in completion[1]:
                    fresh_quantity += values[0]
                    fresh_packaging += converted
            if (
                found
                and line.product_id.uom_id.compare(quantity, line.quantity_product_uom)
                == 0
            ):
                line.product_packaging_quantity = packaging_quantity
            elif (
                not force_qty
                and not line.move_id._should_bypass_reservation()
                and not line.location_id.should_bypass_reservation()
                and fresh_quantity > 0
                and (
                    line.move_id.id,
                    line.location_id.id,
                    line.lot_id.id,
                    line.package_id.id,
                    line.owner_id.id,
                )
                in completion[2]
                and line.product_id.uom_id.compare(
                    fresh_quantity, line.quantity_product_uom
                )
                == 0
            ):
                line.product_packaging_quantity = fresh_packaging
        return res
