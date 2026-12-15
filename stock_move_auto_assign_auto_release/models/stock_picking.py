# Copyright 2022 ACSONE SA/NV
# Copyright 2024 Michael Tietz (MT Software) <mtietz@mt-software.de>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.osv.expression import NEGATIVE_TERM_OPERATORS

from odoo.addons.queue_job.exception import RetryableJobError
from odoo.addons.queue_job.job import identity_exact


class StockPicking(models.Model):

    _inherit = "stock.picking"

    is_auto_release_allowed = fields.Boolean(
        compute="_compute_is_auto_release_allowed",
        search="_search_is_auto_release_allowed",
    )

    @api.model
    def _is_auto_release_allowed_depends(self):
        return ["state", "last_release_date", "printed", "release_ready"]

    @api.depends(lambda self: self._is_auto_release_allowed_depends())
    def _compute_is_auto_release_allowed(self):
        auto_releaseable_pickings = self.filtered_domain(
            self._is_auto_release_allowed_domain
        )
        auto_releaseable_picking_ids = set(auto_releaseable_pickings.ids)
        for picking in self:
            picking.is_auto_release_allowed = picking.id in auto_releaseable_picking_ids

    @property
    def _is_auto_release_allowed_domain(self):
        return [
            ("state", "not in", ("done", "cancel")),
            ("printed", "!=", True),
            ("release_ready", "=", True),
        ]

    @api.model
    def _search_is_auto_release_allowed(self, operator, value):
        if "in" in operator:
            raise ValueError(f"Invalid operator {operator}")
        negative_op = operator in NEGATIVE_TERM_OPERATORS
        is_auto_release_allowed = (value and not negative_op) or (
            not value and negative_op
        )
        domain = self._is_auto_release_allowed_domain
        if not is_auto_release_allowed:
            domain = [("id", "not in", self.search(domain).ids)]
        return domain

    def _delay_auto_release_available_to_promise(self):
        for picking in self:
            picking.with_delay(
                identity_key=identity_exact,
                description=_(
                    "Auto release available to promise %(name)s", name=picking.name
                ),
            ).auto_release_available_to_promise()

    def _lock_products_for_auto_release(self):
        """Only one job at a time may release a product

        Releasing reserves the quants of the product, so jobs running in parallel
        fail on each other with a serialization error after having done all the
        work. The locks are freed at the end of the transaction.
        """
        products = self.move_lines.filtered(
            lambda move: move.state not in ("done", "cancel")
        ).product_id
        if not products:
            return
        self.env.cr.execute(
            """
            SELECT bool_and(pg_try_advisory_xact_lock(hashtext(%s), product_id))
            FROM unnest(%s) AS product_id
            """,
            ("stock_move_auto_assign_auto_release", products.ids),
        )
        if not self.env.cr.fetchone()[0]:
            # The seconds are required: the retry pattern does not match as long
            # as the retries are ignored
            raise RetryableJobError(
                _("Another job is releasing the same products"),
                seconds=(5, 15),
                ignore_retry=True,
            )

    def auto_release_available_to_promise(self):
        self._lock_products_for_auto_release()
        to_release = self.filtered("is_auto_release_allowed")
        to_release.release_available_to_promise()
        return to_release
