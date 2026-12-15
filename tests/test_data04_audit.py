import gzip
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_data04_packets import scan
from audit_data04_callbacks import compare


class PacketAuditTests(unittest.TestCase):
    def demo(self):
        header = bytearray(352)
        header[:16] = b"spring demofile\0"
        struct.pack_into("<ii", header, 16, 5, 352)
        header[24:34] = b"2026.07.04"
        packets = [bytes([i]) for i in (2, 12, 11, 50, 30, 2, 11)]
        stream = b"".join(struct.pack("<fI", 0, len(p)) + p for p in packets)
        struct.pack_into("<ii", header, 304, 0, len(stream))
        return bytes(header) + stream

    def test_gameover_boundary_and_compression(self):
        raw = self.demo()
        result = scan(gzip.compress(raw))
        self.assertEqual(result["first_gameover_frame"], 0)
        self.assertEqual(result["last_frame"], 1)
        self.assertEqual(result["through_first_gameover"]["COMMAND"], 1)
        self.assertEqual(result["all_counts"]["COMMAND"], 2)
        self.assertEqual(result["through_first_gameover"]["LUAMSG"], 1)
        with self.assertRaises(ValueError):
            scan(raw[:-1])

    def test_callback_multiplicity_and_unknown_execution(self):
        command = dict(frame=3, unit_ids=[7, 8], command_id=12, params=[1])
        event = dict(kind="command", frame=3, command=dict(unitIDs=[7], commandID=12, params=[1]))
        result = compare([command], [event, event])
        self.assertEqual(result["exact_signature_candidates"], 1)
        self.assertEqual(result["requests_without_exact_candidate"], 1)
        self.assertEqual(result["callbacks_without_exact_candidate"], 1)
        self.assertEqual(result["execution_success"], "unknown")


if __name__ == "__main__":
    unittest.main()
