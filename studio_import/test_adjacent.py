import unittest
class Adjacent(unittest.TestCase):
    def test_pair_evidence_never_moves_a_frame_to_another_roll(self):
        from studio_import.adjacent import review
        result=review([{'roll':1,'start_ms':0,'end_ms':10},{'roll':2,'start_ms':10,'end_ms':20}], [('a',2,1),('b',4,2),('c',12,None),('d',14,3)],lambda a,b: abs(a-b)*100,60)
        self.assertEqual(result['rows'],[{'roll':1,'frames':['a']},{'roll':2,'frames':['d']}]); self.assertEqual({r['id'] for r in result['holds']},{'b','c'})
