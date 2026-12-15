# Copyright 2026 Michael Tietz (MT Software) <mtietz@mt-software.de>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from contextlib import closing
from datetime import datetime

from psycopg2 import errorcodes
from psycopg2.extensions import TransactionRollbackError

from odoo.tools import mute_logger

from odoo.addons.queue_job.exception import RetryableJobError
from odoo.addons.queue_job.tests.common import trap_jobs
from odoo.addons.stock_available_to_promise_release.tests.common import (
    PromiseReleaseCommonCase,
)


class TestAutoReleaseConcurrency(PromiseReleaseCommonCase):
    """Run the release jobs of two pickings in two concurrent transactions.

    The other cursors only see committed records, so the records of this class
    are committed and deleted again at the end.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(
                cls.env.context,
                tracking_disable=True,
                test_queue_job_no_delay=True,
            )
        )
        cls.wh.delivery_route_id.available_to_promise_defer_pull = True
        cls.shipping1 = cls._out_picking(
            cls._create_picking_chain(
                cls.wh, [(cls.product1, 10)], date=datetime(2019, 9, 2, 16, 0)
            )
        )
        cls.shipping2 = cls._out_picking(
            cls._create_picking_chain(
                cls.wh, [(cls.product1, 10)], date=datetime(2019, 9, 3, 16, 0)
            )
        )
        cls.shipping_product2 = cls._out_picking(
            cls._create_picking_chain(
                cls.wh, [(cls.product2, 10)], date=datetime(2019, 9, 4, 16, 0)
            )
        )
        cls._update_qty_in_location(cls.loc_bin1, cls.product1, 100)
        cls._update_qty_in_location(cls.loc_bin1, cls.product2, 100)
        cls.addClassCleanup(cls._delete_committed_records)
        cls.env.cr.commit()

    @classmethod
    def _delete_committed_records(cls):
        with closing(cls.registry.cursor()) as cr:
            env = cls.env(cr=cr, context=dict(cls.env.context, active_test=False))
            env.clear()
            products = (
                cls.product1 | cls.product2 | cls.product3 | cls.product4
            ).with_env(env)
            moves = env["stock.move"].search([("product_id", "in", products.ids)])
            pickings = moves.picking_id
            groups = moves.group_id
            # Cancelling reserved moves enqueues jobs. The pickings before the
            # shippings go first, cancelling a shipping reserves them again
            moves._do_unreserve()
            moves.move_orig_ids._action_cancel()
            moves._action_cancel()
            pickings.unlink()
            groups.unlink()
            env["stock.quant"].search(
                [("product_id", "in", products.ids)]
            ).sudo().unlink()
            products.product_tmpl_id.unlink()
            # The name of a warehouse is unique: one left behind, even archived,
            # breaks the other tests using the same common class
            warehouse = cls.wh.with_env(env)
            rules = env["stock.rule"].search([("warehouse_id", "=", warehouse.id)])
            routes = warehouse.route_ids | rules.route_id.filtered(
                lambda route: route.rule_ids <= rules
            )
            picking_types = env["stock.picking.type"].search(
                [("warehouse_id", "=", warehouse.id)]
            )
            sequences = picking_types.sequence_id
            locations = env["stock.location"].search(
                [("id", "child_of", warehouse.view_location_id.id)]
            )
            rules.unlink()
            warehouse.unlink()
            picking_types.exists().unlink()
            routes.unlink()
            sequences.unlink()
            locations.unlink()
            cr.commit()  # pylint: disable=invalid-commit

    def _perform_job(self, job, cr):
        """Perform the job with the given cursor, like the job runner does"""
        # The ORM cache is shared by all the cursors of a thread
        self.env.clear()
        job.recordset = job.recordset.with_env(self.env(cr=cr))
        job.perform()
        job.recordset.flush()

    def test_job_is_postponed_while_product_is_locked(self):
        """The second job is retried later as long as the first one is running"""
        pickings = self.shipping1 | self.shipping2
        with trap_jobs() as trap:
            pickings._delay_auto_release_available_to_promise()
            job1, job2 = trap.enqueued_jobs
        with closing(self.registry.cursor()) as cr1, closing(
            self.registry.cursor()
        ) as cr2:
            self._perform_job(job1, cr1)
            self.assertFalse(job1.recordset.move_lines.need_release)
            with self.assertRaises(RetryableJobError) as cm:
                self._perform_job(job2, cr2)
            self.assertEqual(cm.exception.seconds, (5, 15))
            # Waiting for the lock does not use up the retries of the job
            self.assertEqual(job2.retry, 0)
            # The end of the first transaction frees the lock
            cr1.rollback()
            cr2.rollback()
            self._perform_job(job2, cr2)
            self.assertFalse(job2.recordset.move_lines.need_release)
            cr2.rollback()

    def test_jobs_of_different_products_in_parallel(self):
        """Pickings without a common product do not block each other"""
        pickings = self.shipping2 | self.shipping_product2
        self.assertTrue(all(move.need_release for move in pickings.move_lines))
        with trap_jobs() as trap:
            pickings._delay_auto_release_available_to_promise()
            job1, job2 = trap.enqueued_jobs
        with closing(self.registry.cursor()) as cr1, closing(
            self.registry.cursor()
        ) as cr2:
            self._perform_job(job1, cr1)
            self.assertFalse(job1.recordset.move_lines.need_release)
            self._perform_job(job2, cr2)
            self.assertFalse(job2.recordset.move_lines.need_release)
            cr1.rollback()
            cr2.rollback()

    def test_job_started_before_the_other_one_is_done(self):
        """The lock is free again, but the transaction does not see the changes

        The job runner retries a job failing with a serialization error.
        """
        pickings = self.shipping1 | self.shipping2
        with trap_jobs() as trap:
            pickings._delay_auto_release_available_to_promise()
            job1, job2 = trap.enqueued_jobs
        with closing(self.registry.cursor()) as cr1, closing(
            self.registry.cursor()
        ) as cr2:
            # The second transaction starts before the first job is done
            cr2.execute("SELECT 1")
            self._perform_job(job1, cr1)
            self.assertFalse(job1.recordset.move_lines.need_release)
            cr1.commit()
            with mute_logger("odoo.sql_db"), self.assertRaises(
                TransactionRollbackError
            ) as cm:
                self._perform_job(job2, cr2)
            self.assertEqual(cm.exception.pgcode, errorcodes.SERIALIZATION_FAILURE)
            # Started after the first job is done, the second one succeeds
            cr2.rollback()
            self._perform_job(job2, cr2)
            self.assertFalse(job2.recordset.move_lines.need_release)
            cr2.rollback()
