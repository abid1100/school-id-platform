"""Regression examples for a single, already-scoped synthetic camera session."""
import unittest
from . import engine


def w(r,a,b): return dict(roll=r,start_ms=a,end_ms=b)
def f(name,t): return dict(id=name,time_ms=t)


class MatchTests(unittest.TestCase):
    def test_distinct_rolls_retakes_and_absent_not_shifted(self):
        windows=[w(3,500,600),w(1,100,200),w(3,300,400)]
        frames=[f('later',550),f('b',140),f('a',120),f('c',330)]
        self.assertEqual(engine.assign(windows,frames),{'rows':[{'roll':1,'frames':['a','b']},{'roll':3,'frames':['c','later']}],'holds':[]})

    def test_no_invention_of_faces_or_confirmations(self):
        self.assertEqual(engine.assign([w(9,1,20)],[]),{'rows':[{'roll':9,'frames':[]}],'holds':[]})

    def test_ties_and_uncertain_boundary_never_guess(self):
        frames=[f('start',10),f('left',99),f('right',101),f('edge',100),f('ok',150),f('out',300)]
        out=engine.assign([w(1,10,100),w(2,100,200)],frames,2)
        self.assertEqual(out['rows'],[{'roll':1,'frames':[]},{'roll':2,'frames':['ok']}]); self.assertEqual({x['id'] for x in out['holds']},{'start','left','right','edge','out'});self.assertTrue(all(x['reason'] for x in out['holds']))

    def test_ambiguous_exact_tick_is_held_even_without_tolerance(self):
        out=engine.assign([w(1,10,20),w(2,20,30)],[f('exact',20)])
        self.assertEqual([x['id'] for x in out['holds']],['exact'])

    def test_duplicate_identifiers_and_malformed_input_fail_closed(self):
        for windows,frames,tol in [([w(1,1,4)],[f('dup',2),f('dup',3)],0),([w(1,1,4),w(2,2,6)],[],0),([w(1,4,4)],[],0),([w(0,1,2)],[],0),([w(True,1,2)],[],0),([],[f('x',False)],0),([],[f('',1)],0),([],[], -1),([],[], True)]:
            with self.subTest(windows=windows,frames=frames,tol=tol),self.assertRaises(ValueError):engine.assign(windows,frames,tol)

    def test_deterministic_replay_and_input_is_untouched(self):
        windows=[w(10,60,90),w(2,2,30)];frames=[f('second',10),f('first',10),f('gap',46)]
        self.assertEqual(engine.assign(windows,frames),engine.assign(windows,frames));self.assertEqual(windows[0]['roll'],10);self.assertEqual(engine.assign(windows,frames)['rows'][0]['frames'],['second','first'])
