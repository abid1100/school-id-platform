import json
from pathlib import Path
import subprocess
import sys
import unittest
from .engine import assign


class RehearsalCLI(unittest.TestCase):
    def run_cmd(self, text):
        return subprocess.run([sys.executable,'-m','shootmatch'], input=text, text=True,
                              capture_output=True, cwd=Path(__file__).resolve().parents[1],timeout=10)

    def test_local_pipe_round_trip(self):
        result=self.run_cmd(json.dumps({'windows':[{'roll':2,'start_ms':10,'end_ms':20}], 'frames':[{'id':'X','time_ms':15}], 'tolerance_ms':1}))
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),{'rows':[{'roll':2,'frames':['X']}],'holds':[]})

    def test_invalid_input_returns_no_partial_export(self):
        for blob in ['{}','[]','null','{','{"windows":{},"frames":[]}','{"windows":[],"frames":[],"tolerance_ms":-1}']:
            with self.subTest(blob=blob):
                result=self.run_cmd(blob);self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'');self.assertNotIn('Traceback',result.stderr)
