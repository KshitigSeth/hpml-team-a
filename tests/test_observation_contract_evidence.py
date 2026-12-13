"""Check the published observation handoff through its restore and build entry points."""

import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build_match_unit_tables import DEFAULT_RELEASE, VERSION_EVIDENCE, build
from validate_production_fixture import evaluate
from verify_controlled_bundle import verify


DATA02 = ROOT / 'evidence/data-02/observation-contract-v1'
DATA03 = ROOT / 'evidence/data-03/observation-contract-v1'


class ObservationEvidenceTest(unittest.TestCase):
    def test_release_tables_reproduce_and_do_not_conflate_engine_ids(self):
        report = build(DEFAULT_RELEASE, sorted(VERSION_EVIDENCE.glob('units-test-*.json')),
                       VERSION_EVIDENCE / 'unit_vocabulary.json')
        self.assertEqual(report, json.loads((DATA02 / 'match-unit-tables-v1.json').read_text()))
        standard_match = '326cb16ab00eda55152b7a10a7e5433b'
        extra_match = 'f4e1b16a2896f1b927a228e3fefdefd3'
        tables = []
        for replay in (standard_match, extra_match):
            table = report['tables'][report['matches'][replay]['table_sha256']]
            engine = json.loads((DATA02 / f'engine-unit-table-{replay}.json').read_text())
            self.assertEqual(engine['units'], dict((str(i), name) for i, name in enumerate(table['unit_names'], 1)))
            tables.append(table)
        a, b = tables
        self.assertEqual(a['unit_names'][343], 'corexp')
        self.assertEqual(b['unit_names'][343], 'corcom')
        self.assertEqual(a['vocabulary_ids'][302], b['vocabulary_ids'][343])

    def test_raw_archives_reproduce_controlled_results(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            report = verify(DATA03 / 'controlled-suite-results.tar.gz', root / 'restored')
            self.assertEqual(report, json.loads((DATA03 / 'verification.json').read_text()))

            log = root / 'production.log'
            with tarfile.open(DATA02 / 'production-fixture.tar.gz', 'r:gz') as archive:
                with archive.extractfile('data/infolog.txt') as source:
                    log.write_bytes(source.read())
            self.assertEqual(evaluate(log), json.loads((DATA02 / 'production-validation.json').read_text()))
            content = log.read_bytes().splitlines(keepends=True)
            log.write_bytes(b''.join(line for line in content if b'DATA02_PRODUCTION_JSON ' not in line))
            with self.assertRaisesRegex(ValueError, 'Expected every paired'):
                evaluate(log)
