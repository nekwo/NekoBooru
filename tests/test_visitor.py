"""Whom a proxy may speak for: a visitor cannot choose the address they are counted under."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.requests import HTTPConnection


def request(peer: str, *forwarded_for: str, **headers: str) -> HTTPConnection:
    sent = [("x-forwarded-for", value) for value in forwarded_for]
    sent += [(name.replace("_", "-"), value) for name, value in headers.items()]
    return HTTPConnection({
        "type": "http", "scheme": "http", "client": (peer, 50000),
        "headers": [(name.encode(), value.encode()) for name, value in sent],
    })


class VisitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app import core

        cls.core = core

    def trusting(self, proxies: str):
        return patch.object(self.core.settings, "trusted_proxies", proxies)

    def test_only_a_trusted_proxy_names_the_visitor(self):
        for trusted, asked, visitor in (
            ("", request("127.0.0.1", "203.0.113.9"), "127.0.0.1"),
            ("10.0.0.0/8", request("198.51.100.7", "203.0.113.9"), "198.51.100.7"),
            ("10.0.0.0/8", request("10.0.0.2", "203.0.113.9"), "203.0.113.9"),
            ("10.0.0.0/8", request("::ffff:10.0.0.2", "203.0.113.9:4711"), "203.0.113.9"),
            # What the visitor sent themselves stands before what the proxies added.
            ("10.0.0.0/8", request("10.0.0.2", "192.0.2.1, 203.0.113.9, 10.0.0.3"), "203.0.113.9"),
            ("10.0.0.0/8", request("10.0.0.2", "192.0.2.1", "203.0.113.9"), "203.0.113.9"),
            ("10.0.0.0/8", request("10.0.0.2", "192.0.2.1, nonsense"), "10.0.0.2"),
            ("10.0.0.0/8", request("10.0.0.2"), "10.0.0.2"),
        ):
            with self.subTest(trusted=trusted, visitor=visitor), self.trusting(trusted):
                self.assertEqual(self.core.visitor_address(asked), visitor)

    def test_a_visitor_with_many_ipv6_addresses_counts_as_one(self):
        self.assertEqual(self.core.visitor_network(request("2001:db8:1:2::1")), self.core.visitor_network(request("2001:db8:1:2:ffff::9")))
        self.assertNotEqual(self.core.visitor_network(request("2001:db8:1:2::1")), self.core.visitor_network(request("2001:db8:1:3::1")))

    def test_only_a_trusted_proxy_says_it_was_https(self):
        asked = request("10.0.0.2", x_forwarded_proto="https")
        self.assertFalse(self.core.came_over_https(asked))
        with self.trusting("10.0.0.2"):
            self.assertTrue(self.core.came_over_https(asked))
            self.assertFalse(self.core.came_over_https(request("10.0.0.2")))


if __name__ == "__main__":
    unittest.main()
