# Copyright 2024 ACSONE SA/NV
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import warnings

from lxml import etree

from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tests.common import new_test_user
from odoo.tools.safe_eval import safe_eval

from odoo.addons.base.tests.common import BaseCommon

from ..models.stock_location import PENDING_MOVE_DOMAIN


class TestLocationPendingMove(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stock = cls.env.ref("stock.stock_location_stock")
        cls.location, cls.other_location, cls.empty_location, cls.child_location = (
            cls.env["stock.location"].create(
                [
                    {"name": name, "location_id": cls.stock.id}
                    for name in (
                        "Pending test",
                        "Other test",
                        "Empty test",
                        "Child test",
                    )
                ]
            )
        )
        cls.child_location.location_id = cls.location
        cls.product = cls.env["product.product"].create({"name": "Pending move test"})
        cls.pending_in = cls.env["stock.move"]
        cls.pending_out = cls.env["stock.move"]
        # Explicit states isolate selection tests from reservation workflows.
        for state in (
            "draft",
            "waiting",
            "confirmed",
            "partially_available",
            "assigned",
            "done",
            "cancel",
        ):
            for source, destination, direction in (
                (cls.other_location, cls.location, "incoming"),
                (cls.location, cls.other_location, "outgoing"),
                (cls.other_location, cls.child_location, "child"),
            ):
                move = cls.env["stock.move"].create(
                    {
                        "product_id": cls.product.id,
                        "product_uom_qty": 1,
                        "product_uom": cls.product.uom_id.id,
                        "location_id": source.id,
                        "location_dest_id": destination.id,
                        "state": state,
                    }
                )
                cls.env["stock.move.line"].create(
                    {
                        "move_id": move.id,
                        "product_id": cls.product.id,
                        "product_uom_id": cls.product.uom_id.id,
                        "location_id": source.id,
                        "location_dest_id": destination.id,
                        "quantity": 1,
                    }
                )
                if state in ("waiting", "confirmed", "partially_available", "assigned"):
                    if direction == "incoming":
                        cls.pending_in |= move
                    elif direction == "outgoing":
                        cls.pending_out |= move

    def test_pending_incoming_and_outgoing_moves(self):
        self.assertEqual(
            set(self.location.pending_in_move_ids.ids), set(self.pending_in.ids)
        )
        self.assertEqual(
            set(self.location.pending_out_move_ids.ids), set(self.pending_out.ids)
        )
        action = self.location.action_show_pending_stock_moves()
        selected = self.env["stock.move"].search(action["domain"])
        self.assertEqual(
            set(selected.ids), set((self.pending_in | self.pending_out).ids)
        )
        self.assertEqual(len(selected), 8)

    def test_pending_incoming_and_outgoing_move_lines(self):
        self.assertEqual(
            set(self.location.pending_in_move_line_ids.ids),
            set(self.pending_in.move_line_ids.ids),
        )
        self.assertEqual(
            set(self.location.pending_out_move_line_ids.ids),
            set(self.pending_out.move_line_ids.ids),
        )
        action = self.location.action_show_pending_stock_move_lines()
        selected = self.env["stock.move.line"].search(action["domain"])
        expected = (self.pending_in | self.pending_out).move_line_ids
        self.assertEqual(set(selected.ids), set(expected.ids))
        self.assertEqual(len(selected), 8)

    def test_non_pending_states_are_excluded(self):
        for method, model in (
            ("action_show_pending_stock_moves", "stock.move"),
            ("action_show_pending_stock_move_lines", "stock.move.line"),
        ):
            for state in ("draft", "done", "cancel"):
                with self.subTest(model=model, state=state):
                    excluded = self.env[model].search(
                        [
                            ("product_id", "=", self.product.id),
                            ("state", "=", state),
                        ]
                    )
                    self.assertTrue(excluded)
                    action = getattr(self.location, method)()
                    selected = self.env[model].search(action["domain"])
                    self.assertFalse(selected & excluded)

    def test_empty_location_actions(self):
        for method, model in (
            ("action_show_pending_stock_moves", "stock.move"),
            ("action_show_pending_stock_move_lines", "stock.move.line"),
        ):
            with self.subTest(model=model):
                action = getattr(self.empty_location, method)()
                self.assertEqual(action["domain"], [("id", "in", [])])
                self.assertFalse(self.env[model].search(action["domain"]))

    def test_pending_action_filters(self):
        for method, model, pending_filter, location_filter in (
            (
                "action_show_pending_stock_moves",
                "stock.move",
                None,
                "search_default_groupby_location_id",
            ),
            (
                "action_show_pending_stock_move_lines",
                "stock.move.line",
                "search_default_todo",
                "search_default_by_location",
            ),
        ):
            with self.subTest(model=model):
                action = getattr(self.location, method)()
                context = safe_eval(action["context"])
                self.assertEqual(action["res_model"], model)
                self.assertEqual(action["type"], "ir.actions.act_window")
                self.assertNotIn("search_default_done", context)
                if pending_filter:
                    self.assertTrue(context[pending_filter])
                else:
                    self.assertNotIn("search_default_future", context)
                self.assertTrue(context[location_filter])

    def test_partially_available_moves_survive_default_filters(self):
        action = self.location.action_show_pending_stock_moves()
        context = safe_eval(action["context"])
        search_view = self.env["stock.move"].get_view(
            view_id=self.env.ref("stock.view_move_search").id,
            view_type="search",
        )
        search = etree.fromstring(search_view["arch"])
        filter_domains = [
            safe_eval(node.get("domain", "[]"))
            for node in search.xpath(".//filter[@name]")
            if context.get("search_default_" + node.get("name"))
        ]
        visible = self.env["stock.move"].search(
            Domain.AND([action["domain"], *filter_domains])
        )
        expected = self.pending_in | self.pending_out
        partial = expected.filtered(lambda move: move.state == "partially_available")
        self.assertEqual(len(partial), 2)
        self.assertEqual(
            set(visible.ids),
            set(expected.ids),
            "Default screen filters must keep partially available incoming "
            "and outgoing moves.",
        )

    def test_inventory_user_can_open_pending_actions(self):
        user = new_test_user(
            self.env,
            login="pending_move_inventory_user",
            groups="stock.group_stock_user,stock.group_stock_multi_locations",
            context={"no_reset_password": True},
        )
        self.assertFalse(user.has_group("stock.group_stock_manager"))
        self.assertFalse(user.has_group("base.group_system"))
        location = self.location.with_user(user)
        self.assertFalse(location.env.su)
        location.check_access("read")
        expected_moves = self.pending_in | self.pending_out
        for method, model, expected in (
            ("action_show_pending_stock_moves", "stock.move", expected_moves),
            (
                "action_show_pending_stock_move_lines",
                "stock.move.line",
                expected_moves.move_line_ids,
            ),
        ):
            with self.subTest(model=model):
                action = getattr(location, method)()
                selected = self.env[model].with_user(user).search(action["domain"])
                self.assertEqual(set(selected.ids), set(expected.ids))
                self.assertEqual(len(selected.read(["product_id"])), 8)

    def test_pending_actions_respect_active_company(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Pending company B"})
        shared, other = self.env["stock.location"].create(
            [
                {"name": name, "company_id": False}
                for name in ("Shared pending location", "Shared counterpart")
            ]
        )
        private_b = self.env["stock.location"].create(
            {"name": "Company B private location", "company_id": company_b.id}
        )
        moves_by_company = {}
        for company in (company_a, company_b):
            moves = (
                self.env["stock.move"]
                .with_company(company)
                .create(
                    [
                        {
                            "product_id": self.product.id,
                            "product_uom": self.product.uom_id.id,
                            "product_uom_qty": 1,
                            "location_id": source.id,
                            "location_dest_id": destination.id,
                            "company_id": company.id,
                            "state": "confirmed",
                        }
                        for source, destination in ((shared, other), (other, shared))
                    ]
                )
            )
            self.env["stock.move.line"].with_company(company).create(
                [
                    {
                        "move_id": move.id,
                        "product_id": self.product.id,
                        "product_uom_id": self.product.uom_id.id,
                        "location_id": move.location_id.id,
                        "location_dest_id": move.location_dest_id.id,
                        "quantity": 1,
                    }
                    for move in moves
                ]
            )
            moves_by_company[company.id] = moves

        user = new_test_user(
            self.env,
            login="pending_multi_company_user",
            groups="stock.group_stock_user,stock.group_stock_multi_locations",
            company_id=company_a.id,
            company_ids=[(6, 0, (company_a | company_b).ids)],
            context={"no_reset_password": True},
        )
        self.assertFalse(user.has_group("stock.group_stock_manager"))
        for company, forbidden_company in (
            (company_a, company_b),
            (company_b, company_a),
        ):
            location = shared.with_user(user).with_context(
                allowed_company_ids=[company.id]
            )
            self.assertFalse(location.env.su)
            self.assertEqual(location.env.company, company)
            for method, model, field in (
                ("action_show_pending_stock_moves", "stock.move", None),
                (
                    "action_show_pending_stock_move_lines",
                    "stock.move.line",
                    "move_line_ids",
                ),
            ):
                with self.subTest(company=company.name, model=model):
                    expected = moves_by_company[company.id]
                    forbidden = moves_by_company[forbidden_company.id]
                    if field:
                        expected = expected[field]
                        forbidden = forbidden[field]
                    action = getattr(location, method)()
                    self.assertEqual(set(action["domain"][0][2]), set(expected.ids))
                    selected = location.env[model].search(action["domain"])
                    self.assertEqual(set(selected.ids), set(expected.ids))
                    self.assertEqual(len(selected.read(["product_id"])), 2)
                    self.assertFalse(selected & forbidden)
                    with self.assertRaises(AccessError):
                        location.env[model].browse(forbidden.ids).read(["product_id"])
        with self.assertRaises(AccessError):
            private_b.with_user(user).with_context(
                allowed_company_ids=[company_a.id]
            ).read(["name"])

    def test_pending_move_lines_survive_default_filters(self):
        user = new_test_user(
            self.env,
            login="pending_line_filter_user",
            groups="stock.group_stock_user,stock.group_stock_multi_locations",
            context={"no_reset_password": True},
        )
        location = self.location.with_user(user)
        action = location.action_show_pending_stock_move_lines()
        context = safe_eval(action["context"])
        self.assertTrue(context["search_default_todo"])
        self.assertNotIn("search_default_done", context)
        search_view = location.env["stock.move.line"].get_view(
            view_id=self.env.ref("stock.stock_move_line_view_search").id,
            view_type="search",
        )
        search = etree.fromstring(search_view["arch"])
        self.assertTrue(search.xpath(".//filter[@name='todo']"))
        filter_domains = [
            safe_eval(node.get("domain", "[]"))
            for node in search.xpath(".//filter[@name]")
            if context.get("search_default_" + node.get("name"))
        ]
        visible = location.env["stock.move.line"].search(
            Domain.AND([action["domain"], *filter_domains])
        )
        expected = (self.pending_in | self.pending_out).move_line_ids
        self.assertEqual(set(visible.ids), set(expected.ids))
        self.assertEqual(len(visible), 8)
        self.assertEqual(
            set(visible.mapped("state")),
            {"waiting", "confirmed", "partially_available", "assigned"},
        )

    def test_location_pending_move(self):
        # Check that the action domain is well filled with pending moves ids.
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            domain = Domain.AND(
                [
                    [
                        "|",
                        ("location_id", "=", self.stock.id),
                        ("location_dest_id", "=", self.stock.id),
                    ],
                    PENDING_MOVE_DOMAIN,
                ]
            )
        moves = self.env["stock.move"].search(domain)
        action = self.stock.action_show_pending_stock_moves()
        self.assertLessEqual(
            {"domain": [("id", "in", moves.ids)]}.items(), action.items()
        )

    def test_location_pending_move_line(self):
        # Check that the action domain is well filled with pending move lines ids.
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            domain = Domain.AND(
                [
                    [
                        "|",
                        ("location_id", "=", self.stock.id),
                        ("location_dest_id", "=", self.stock.id),
                    ],
                    PENDING_MOVE_DOMAIN,
                ]
            )
        move_lines = self.env["stock.move.line"].search(domain)
        action = self.stock.action_show_pending_stock_move_lines()
        self.assertLessEqual(
            {"domain": [("id", "in", move_lines.ids)]}.items(), action.items()
        )
