import tempfile, unittest, json
from pathlib import Path
from experiment_tracker import Tracker
class TrackingTests(unittest.TestCase):
    def test_report_and_privacy(self):
        with tempfile.TemporaryDirectory() as d:
            t=Tracker(d); r=t.start('secret','demo','synthetic'); t.detail(r,'model',eval_count=4,prompt_eval_count=5,code='secret'); t.event(r,'finish',status='executed',seconds=1); t.evaluate(r,2,3); self.assertEqual(t.report(),1); self.assertNotIn('secret',str(t.db.execute('select payload from events').fetchall())); self.assertIn('False',(Path(d)/'report.md').read_text()); t.db.close()
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            t=Tracker(d,True); r=t.start('demo','m','synthetic'); t.db.close(); t=Tracker(d,True); self.assertEqual(t.report(),1); t.db.close()
