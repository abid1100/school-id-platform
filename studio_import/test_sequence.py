import unittest
from .sequence import dips
class Sequence(unittest.TestCase):
 def test_local_change_despite_high_score(self):
  self.assertEqual(dips([.93,.76,.94],.09),[False,True,False])
 def test_flat_and_empty(self):
  self.assertEqual(dips([.75,.75,.75],.09),[False]*3);self.assertEqual(dips([],.09),[])
