import json
import unittest
from pathlib import Path

from backend import sync_contract as sync


class Contract(unittest.TestCase):
    def test_shared_vectors(self):
        fixtures = Path(__file__).parent / "fixtures/phase8-contract.json"
        seen = set()
        for vector in json.loads(fixtures.read_text(encoding="utf-8")):
            obj = vector["input"]
            raw = sync.logical(obj["type"], obj["scope"], obj["source"], obj["payload"])
            self.assertEqual(raw, vector["bytes"].encode())
            self.assertEqual(sync.fingerprint(raw), vector["digest"])
            self.assertEqual(sync.parse(raw), obj)
            seen.add(raw)
        self.assertEqual(len(seen), 4)

    def test_strict_input(self):
        for raw in (
            b'{"a":1,"a":2}',
            b'{"a":1}\n',
            b'{"a":1e999}',
            b'{"a":"\\ud800"}',
            b"\xef\xbb\xbf{}",
            b'{"a":"\xff"}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                sync.parse(raw)
        for value in (True, -1, 2**53, 1.0):
            with self.assertRaises(ValueError):
                sync.counter(value)
