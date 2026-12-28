#!/usr/bin/env python3
"""Regression tests for the independent receipt checker."""
import tempfile
import unittest
from pathlib import Path
from audit_receipts import audit, parse

VF = "Q,0,0,0,1,0.1,1\nVF,0,0,0,0,0,1,2,0,0,0,0.1,0,0,0,0,0,1,1,0,0\n"
EE = "Q,2,0,0,1,0.1,2\nEE,0,0,0,0,1,1,0.1,0,1,0,0,0,0,0,0\nEE,0,0,0,0,1,2,0.1,0,1,0,0,0,0,0,0\n"
FACE = "F,1,2,0.1,1\nL,1,2,0,0,0\n"

class ReceiptTests(unittest.TestCase):
    def run_pair(self, left, right):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d)/"a.txt", Path(d)/"b.txt"
            a.write_text(left)
            b.write_text(right)
            return audit(a,b)

    def test_valid_vf_ee_and_face_link(self):
        r = self.run_pair(VF+EE+FACE,VF+EE+FACE)
        self.assertEqual(r["contacts"],3)
        self.assertEqual(r["links"],1)
        self.assertEqual(r["order_2"],0)

    def test_order_only(self):
        h,a,b = EE.splitlines()
        r = self.run_pair(VF+EE+FACE,VF+"\n".join([h,b,a])+"\n"+FACE)
        self.assertEqual(r["order_2"],1)

    def test_changed_payload(self):
        with self.assertRaises(ValueError):
            self.run_pair(VF+EE+FACE,VF+EE.replace("0.1,0,1","0.2,0,1",1)+FACE)

    def test_invalid_link(self):
        broken = FACE.replace("0,0,0\n","0,0,1\n")
        with self.assertRaises(ValueError):
            self.run_pair(VF+EE+broken,VF+EE+broken)

    def test_wrong_query_association(self):
        bad = EE.replace("EE,0,0","EE,0,9",1)
        with self.assertRaises(ValueError):
            self.run_pair(VF+bad+FACE,VF+bad+FACE)

    def test_duplicate_query(self):
        with self.assertRaises(ValueError):
            self.run_pair(VF+VF+EE+FACE,VF+VF+EE+FACE)

if __name__ == "__main__":
    unittest.main()
