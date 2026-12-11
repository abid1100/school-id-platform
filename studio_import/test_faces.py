from pathlib import Path
import unittest
from studio_import.faces import FaceLab,recognition_blob

@unittest.skipUnless(Path('photo-eval/images/S01C01.jpg').exists(),'local synthetic photo evaluation')
class Faces(unittest.TestCase):
    def test_arcface_input_is_normalized(self):
        import numpy as np
        pixels=np.zeros((112,112,3),dtype=np.uint8);pixels[0,0,0]=255
        blob=recognition_blob(pixels)
        self.assertEqual(float(blob.min()),-1.0);self.assertEqual(float(blob.max()),1.0)
    @classmethod
    def setUpClass(cls): cls.lab=FaceLab(Path('model_assets'))
    def test_yunet_detects_and_sface_returns_unit_embedding(self):
        detected=self.lab.embed(Path('photo-eval/images/S01C01.jpg').read_bytes(),'sface')
        self.assertEqual(len(detected['faces']),1)
        self.assertAlmostEqual(sum(x*x for x in detected['faces'][0]['embedding']),1,places=5)
