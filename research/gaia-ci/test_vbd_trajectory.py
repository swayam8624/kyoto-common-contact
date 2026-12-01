import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AUDIT=Path(__file__).with_name('audit_vbd_trajectory.py')

class TrajectoryAudit(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.arms=[self.root/name for name in ('baseline','repeat','replacement')]
        self.logs=[self.root/(name+'.log') for name in ('baseline','repeat','replacement')]
        for arm in self.arms:
            (arm/'RecoveryStates').mkdir(parents=True)
            for f in (0,1):
                self.state(arm,f,[float(f),0.,0.])
        for i,log in enumerate(self.logs):
            log.write_text(('KYOTO_VBD_EE_BATCH 2 4 1\n' if i==2 else '')+'KYOTO_VBD_COMPLETE 1 4 12.5\n')
    def state(self,arm,f,pos):
        path=arm/'RecoveryStates'/f'A{f:08d}.json'
        path.write_text(json.dumps({'frameId':f,'curTime':f*.01,'format':'text','meshesState':[{'position':[pos],'velocities':[[1.,0.,0.]]}]}))
    def run_audit(self,*flags):
        return subprocess.run([sys.executable,str(AUDIT),*map(str,self.arms),'--frames','1','--logs',*map(str,self.logs),*flags],capture_output=True,text=True)
    def test_exact(self):
        p=self.run_audit(); self.assertEqual(p.returncode,0,p.stderr)
        self.assertTrue(json.loads(p.stdout)['strict_equal'])
    def test_divergence(self):
        self.state(self.arms[2],1,[2.,0.,0.]); p=self.run_audit()
        self.assertEqual(p.returncode,2,p.stderr)
        self.assertEqual(json.loads(p.stdout)['frames'][1]['ab_position_max_rms'][0],1.)
    def test_aa_divergence(self):
        self.state(self.arms[1],1,[2.,0.,0.]); self.assertEqual(self.run_audit().returncode,2)
    def test_missing_frame(self):
        (self.arms[2]/'RecoveryStates/A00000001.json').unlink()
        self.assertNotEqual(self.run_audit().returncode,0)
    def test_inactive_replacement(self):
        self.logs[2].write_text('KYOTO_VBD_COMPLETE 1 4 10\n')
        self.assertIn('nonzero actual contact coverage',self.run_audit().stderr)
    def test_no_contacts(self):
        self.logs[2].write_text('KYOTO_VBD_EE_BATCH 2 4 0\nKYOTO_VBD_COMPLETE 1 4 10\n')
        self.assertNotEqual(self.run_audit().returncode,0)
    def test_stationary(self):
        for arm in self.arms: self.state(arm,1,[0.,0.,0.])
        self.assertIn('never moved',self.run_audit().stderr)
    def test_nonfinite(self):
        self.state(self.arms[2],1,[float('nan'),0.,0.]); self.assertNotEqual(self.run_audit().returncode,0)
    def test_initial_mismatch(self):
        self.state(self.arms[2],0,[1.,0.,0.]); self.assertNotEqual(self.run_audit().returncode,0)
    def test_worker_mismatch(self):
        self.logs[2].write_text('KYOTO_VBD_EE_BATCH 2 4 1\nKYOTO_VBD_COMPLETE 1 2 10\n')
        self.assertIn('worker counts differ',self.run_audit().stderr)

    def test_adaptive_fallback(self):
        self.logs[2].write_text('KYOTO_VBD_EE_ROUTE 0 300 4\nKYOTO_VBD_COMPLETE 1 4 10\n')
        p=self.run_audit('--adaptive'); self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)['coverage'][2]['fallback_batches'],1)
    def test_adaptive_selected(self):
        self.logs[2].write_text('KYOTO_VBD_EE_ROUTE 1 700 4\nKYOTO_VBD_EE_BATCH 700 1000 20\nKYOTO_VBD_COMPLETE 1 4 10\n')
        p=self.run_audit('--adaptive'); self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)['coverage'][2]['queries'],700)
    def test_adaptive_wrong_route(self):
        self.logs[2].write_text('KYOTO_VBD_EE_ROUTE 0 700 4\nKYOTO_VBD_COMPLETE 1 4 10\n')
        self.assertIn('disagrees with frozen rule',self.run_audit('--adaptive').stderr)
    def test_adaptive_missing_batch(self):
        self.logs[2].write_text('KYOTO_VBD_EE_ROUTE 1 700 4\nKYOTO_VBD_COMPLETE 1 4 10\n')
        self.assertIn('selected batch coverage mismatch',self.run_audit('--adaptive').stderr)
    def test_adaptive_missing_routes(self):
        self.assertIn('missing adaptive route receipts',self.run_audit('--adaptive').stderr)
    def test_adaptive_baseline_route(self):
        self.logs[0].write_text('KYOTO_VBD_EE_ROUTE 0 300 4\nKYOTO_VBD_COMPLETE 1 4 10\n')
        self.assertIn('baseline unexpectedly routed',self.run_audit('--adaptive').stderr)

if __name__=='__main__': unittest.main()
