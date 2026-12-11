from pathlib import Path
import unittest
from PIL import Image
from studio_import.sheet_crops import gutters,crop_cells,row_gutters

class Sheets(unittest.TestCase):
    def test_detect_white_gutters_not_equal_grid(self):
        with Image.new('RGB',(120,60),'white') as im:
            for a,b in [(2,30),(33,70),(73,110),(113,118)]:
                for x in range(a,b):
                    for y in range(60): im.putpixel((x,y),(120,120,120))
            self.assertEqual(gutters(im,axis=0),[(2,30),(33,70),(73,110),(113,118)])
    def test_each_row_can_have_its_own_grid(self):
        im=Image.new('RGB',(120,60),'white')
        for left,right,top,bottom in [(1,50,1,20),(52,119,1,20),(1,38,23,57),(41,78,23,57),(81,119,23,57)]:
            for x in range(left,right):
                for y in range(top,bottom): im.putpixel((x,y),(120,20,20))
        self.assertEqual(row_gutters(im,[(1,20),(23,57)]),[[(1,50),(52,119)],[(1,38),(41,78),(81,119)]])

    def test_crops_record_all_original_geometry(self):
        im=Image.new('RGB',(300,200),'white')
        cells=crop_cells(im,[(2,98),(102,198),(202,298)],[(2,98),(102,198)])
        self.assertEqual(len(cells),6);self.assertEqual(cells[-1][3],{'row':2,'column':3,'box':[202,102,298,198]})
