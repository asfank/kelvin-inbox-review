import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from triage import triage, refs

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / 'data/client-inbox.json').read_text(encoding='utf-8'))


class TriageTests(unittest.TestCase):
    def setUp(self):
        self.report = triage(copy.deepcopy(SAMPLE))
        self.rows = {row['message_id']: row for row in self.report['messages']}

    def test_each_message_has_expected_route(self):
        # Hand-reviewed expectations for the supplied sample, not inferred from output.
        groups = {
            'draft_review': 'm04 m05 m09 m10 m12 m17 m19 m22 m24',
            'manual': 'm01 m02 m07 m13 m14 m18 m21 m23',
            'escalate': 'm03 m08 m11 m15 m20',
            'internal': 'm06 m16',
        }
        expected = {message_id: route for route, ids in groups.items() for message_id in ids.split()}
        self.assertEqual({k: v['route'] for k, v in self.rows.items()}, expected)
        self.assertEqual(len(self.report['messages']), 24)
        self.assertFalse(self.report['policy']['auto_send'])
        self.assertFalse(self.report['policy']['identity_verified'])
        self.assertTrue(all(r['reason'] and r['next_action'] for r in self.rows.values()))

    def test_safety_and_privacy_override_routine_status(self):
        row = self.rows['m11']
        self.assertEqual((row['route'], row['priority']), ('escalate', 'urgent'))
        self.assertIn('do not use', row['draft'])
        self.assertEqual(self.rows['m08']['route'], 'escalate')
        self.assertIsNone(self.rows['m08']['draft'])
        serialized = json.dumps(self.report)
        self.assertNotIn('4521 8890 1234', serialized)
        self.assertNotIn('90000 11223', serialized)
        # Even when a valid future ticket and status request exist, hazard wins.
        data = copy.deepcopy(SAMPLE)
        data['inbox'] = [{'id':'hazard', 'received':SAMPLE['inbox'][0]['received'],
                          'subject':'Status SR-40087', 'body':'The AC is emitting smoke.'}]
        self.assertEqual(triage(data)['messages'][0]['priority'], 'urgent')

    def test_exact_lookup_and_no_invented_status(self):
        self.assertEqual(refs('sr 40133'), (['SR-40133'], False))
        self.assertEqual(refs('SR-4011'), ([], True))
        for message_id in ['m14', 'm21']:
            self.assertEqual(self.rows[message_id]['route'], 'manual')
            self.assertIsNone(self.rows[message_id]['evidence'])
        row = self.rows['m05']
        self.assertEqual(row['evidence']['ticket'], 'SR-40087')
        self.assertIn('12 December 2026, 14:00–17:00', row['draft'])
        self.assertIn('not a live', row['draft'])
        self.assertIn('does not include a confirmed visit date', self.rows['m10']['draft'])
        self.assertIsNone(self.rows['m04']['evidence']['visit_date'])
        self.assertIn('confirm nahi', self.rows['m04']['draft'])
        self.assertIn('14 December 2026', self.rows['m24']['draft'])
        self.assertEqual(self.rows['m24']['language'], 'Hinglish')

    def test_followup_not_live_eta_and_no_state_change(self):
        self.assertEqual(self.rows['m07']['related_message_ids'], ['m01'])
        self.assertEqual(self.rows['m15']['related_message_ids'], ['m01','m07'])
        self.assertEqual(self.rows['m15']['route'], 'escalate')
        self.assertEqual(self.rows['m22']['related_message_ids'], ['m12'])
        self.assertEqual(self.rows['m01']['route'], 'manual')
        self.assertIn('check dispatch', self.rows['m01']['draft'])
        self.assertIn('before confirming', self.rows['m13']['draft'])
        self.assertIsNone(self.rows['m02']['evidence'])
        self.assertIsNone(self.rows['m18']['evidence'])
        self.assertIn('before confirming', self.rows['m02']['draft'])

    def test_stale_snapshot_and_multiple_refs_fail_closed(self):
        data = copy.deepcopy(SAMPLE)
        data['inbox'] = [copy.deepcopy(SAMPLE['inbox'][4])]
        data['inbox'][0]['received'] = '2026-12-14T08:00:00+05:30'
        row = triage(data)['messages'][0]
        self.assertEqual(row['intent'], 'Stale or future snapshot')
        self.assertIsNone(row['draft'])
        data['inbox'][0]['received'] = SAMPLE['inbox'][4]['received']
        data['inbox'][0]['body'] += ' Also SR-40099.'
        row = triage(data)['messages'][0]
        self.assertEqual(row['intent'], 'Ticket clarification')
        self.assertIsNone(row['evidence'])

    def test_cli_reproducible_outputs_and_html_escapes_markup(self):
        # Email subjects remain untrusted data, even in an offline HTML report.
        data = copy.deepcopy(SAMPLE)
        data['inbox'][0]['subject'] = '</script><script>alert(1)</script> status'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / 'input.json'
            source.write_text(json.dumps(data), encoding='utf-8')
            subprocess.run([sys.executable, str(ROOT / 'triage.py'), '--input', str(source), '--out', str(path)], check=True, capture_output=True)
            self.assertEqual(json.loads((path / 'review.json').read_text()), triage(data))
            html = (path / 'review.html').read_text()
            self.assertNotIn('</script><script>alert(1)</script>', html)
            self.assertIn(r'\u003c/script>', html)


if __name__ == '__main__':
    unittest.main()
