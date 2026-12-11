"""Offline tests; all mutated PDFs stay in memory."""
import sys
import unittest
from io import BytesIO
from pathlib import Path

import pypdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


class CalibrationTests(unittest.TestCase):
    def proof(self):
        self.assertTrue((HERE / 'generate.py').exists(), 'Missing offline generator')
        from generate import generate
        stream = BytesIO()
        generate(stream)
        return stream.getvalue()

    def verify(self, data):
        self.assertTrue((HERE / 'verify.py').exists(), 'Missing independent PDF verifier')
        from verify import verify
        return verify(data)

    def test_extracted_full_and_sparse(self):
        report = self.verify(self.proof())
        self.assertEqual([p['populated'] for p in report['pages']], [10, 10, 3, 3])
        self.assertEqual(report['pages'][3]['slots'][1], [None, 'CAL-13'])
        self.assertIs(report['release_authorized'], False)

    def test_swapped_back_ids_rejected(self):
        writer = pypdf.PdfWriter(clone_from=BytesIO(self.proof()))
        page = writer.pages[1]
        content = page.get_contents().get_data()
        self.assertEqual(content.count(b'(CAL-01)'), 1)
        self.assertEqual(content.count(b'(CAL-02)'), 1)
        stream = pypdf.generic.DecodedStreamObject()
        stream.set_data(content.replace(b'(CAL-01)', b'(TEMP)').replace(b'(CAL-02)', b'(CAL-01)').replace(b'(TEMP)', b'(CAL-02)'))
        page.replace_contents(stream)
        with BytesIO() as out:
            writer.write(out)
            with self.assertRaisesRegex(ValueError, 'page 2 row 1 col 1: expected CAL-02, found CAL-01'):
                self.verify(out.getvalue())

    def test_ink_in_unused_back_rejected(self):
        writer = pypdf.PdfWriter(clone_from=BytesIO(self.proof()))
        page = writer.pages[3]
        stream = pypdf.generic.DecodedStreamObject()
        stream.set_data(page.get_contents().get_data() + b'\n0 g 100 100 2 2 re f\n')
        page.replace_contents(stream)
        with BytesIO() as out:
            writer.write(out)
            with self.assertRaisesRegex(ValueError, 'unused slot contains ink'):
                self.verify(out.getvalue())

    def test_four_a4_pages_in_sheet_order(self):
        doc = pypdf.PdfReader(BytesIO(self.proof()))
        self.assertEqual(len(doc.pages), 4)
        for i, page in enumerate(doc.pages):
            self.assertAlmostEqual(float(page.mediabox.width) * 25.4 / 72, 210, places=3)
            self.assertAlmostEqual(float(page.mediabox.height) * 25.4 / 72, 297, places=3)
            self.assertIn(['FRONT', 'BACK'][i % 2], page.extract_text())


if __name__ == '__main__':
    unittest.main()
