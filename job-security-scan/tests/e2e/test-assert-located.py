#!/usr/bin/env python3
import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("assert-located.py")
SPEC = importlib.util.spec_from_file_location("assert_located", MODULE_PATH)
ASSERT_LOCATED = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ASSERT_LOCATED)


class GoStdlibLocationTests(unittest.TestCase):
    def finding(self, **changes):
        finding = {
            "scanner": "osv",
            "package": "stdlib",
            "file": "go.mod",
            "rule_id": "GO-2026-5972",
        }
        finding.update(changes)
        return finding

    def test_allows_go_stdlib_osv_without_dependency_line(self):
        self.assertTrue(ASSERT_LOCATED.valid_unlocated_go_stdlib(self.finding()))

    def test_does_not_allow_go_module_dependency_without_line(self):
        self.assertFalse(
            ASSERT_LOCATED.valid_unlocated_go_stdlib(
                self.finding(package="golang.org/x/text")
            )
        )

    def test_does_not_allow_other_scanner_file_or_rule(self):
        self.assertFalse(
            ASSERT_LOCATED.valid_unlocated_go_stdlib(self.finding(scanner="trivy"))
        )
        self.assertFalse(
            ASSERT_LOCATED.valid_unlocated_go_stdlib(self.finding(file="go.sum"))
        )
        self.assertFalse(
            ASSERT_LOCATED.valid_unlocated_go_stdlib(
                self.finding(rule_id="CVE-2026-0001")
            )
        )


if __name__ == "__main__":
    unittest.main()
