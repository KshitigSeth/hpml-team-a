"""Guard evidence attribution and inventory completeness, not merely file shape."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]

def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/f'{name}.py')
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


class EvidenceTests(unittest.TestCase):
    def test_ownership_omission_is_separate_from_unexpected_missing(self):
        tool=module('summarize_data02')
        coverage={'inventory_version':'test','source_sha256':'test','scopes':{'human':{'state_rows':1,'diagnostics':{'non_own_queue_intentionally_omitted':2},'fields':{'state.units[].queue':{'missing':3,'empty':1}}}}}
        result=tool.summarize(coverage,{'inventory_version':'test','fields':[]})
        field=result['scopes']['human']['fields']['state.units[].queue']
        self.assertEqual(field['not_applicable_non_own_queue'],2)
        self.assertEqual(field['unexpected_missing'],1)
        self.assertIsNone(field['hidden'])

    def test_catalog_covers_observed_nested_keys(self):
        inventory=json.loads((ROOT/'schemas/observation_field_inventory.json').read_text())
        paths=[f['path'] for f in inventory['fields']]
        self.assertEqual(len(paths),len(set(paths)))
        coverage_path=ROOT/'evidence/data-02/field_coverage.json'
        if not coverage_path.exists(): self.skipTest('full-match evidence not generated')
        keys=json.loads(coverage_path.read_text())['observed_keys']
        prefixes={'unit':'state.units[].','los':'state.units[].los.','queue':'state.units[].queue[].','options':'state.units[].queue[].options.'}
        for group,prefix in prefixes.items():
            for key in keys[group]: self.assertIn(prefix+key,paths)

    def test_scene_verifier_rejects_altered_health(self):
        tool=module('check_data02_scenes')
        opening={'kind':'state','frame':4,'viewTeam':1,'phase':'GameFrame','state':{'resources':{},'units':[{'id':7,'health':100}]}}
        excerpt={'kind':'state_excerpt','frame':4,'viewTeam':1,'phase':'GameFrame','auditOnly':False,'selectedUnitIDs':[7],'resources':{},'units':[{'id':7,'health':99}],'omitted_units':0}
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);(folder/'states.jsonl').write_text(json.dumps(opening)+'\n')
            (folder/'combat.json').write_text(json.dumps({'kind':'combat','records':[excerpt],'observation':'test','limitation':'test'}))
            with self.assertRaisesRegex(ValueError,'units differ'):
                tool.check(folder/'states.jsonl',folder)
