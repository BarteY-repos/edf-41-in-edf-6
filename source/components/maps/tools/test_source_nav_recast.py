import unittest
import numpy as np
from source_nav_world import SurfaceBlock
from source_nav_stream import classify
from source_nav_recast import oriented

class Walkability(unittest.TestCase):
    def make(self,state,profile,deck=False):
        tris=np.array([[[0.,0.,0.],[0.,0.,2.],[2.,0.,2.]],[[0.,8.,0.],[0.,8.,2.],[2.,8.,2.]]])
        return SurfaceBlock(13,1,None,tris,classify(tris,0.,state,profile,deck))
    def test_building(self):
        block=self.make(1,'HUMAN')
        original=block.triangles.copy()
        t,n,collapsed=oriented(block)
        self.assertEqual((n,collapsed),(1,0))
        np.testing.assert_array_equal(t[0],original[0])
        np.testing.assert_array_equal(t[1],original[1,::-1])
        np.testing.assert_array_equal(block.triangles,original)
    def test_overlay(self):
        for state,profile in ((1,'BIG'),(2,'HUMAN')):
            self.assertEqual(len(oriented(self.make(state,profile))[0]),0)
    def test_bridge(self):
        for profile in ('HUMAN','BIG'):
            t,n,c=oriented(self.make(1,profile,True))
            self.assertEqual((len(t),n,c),(2,0,0))
if __name__=='__main__':unittest.main()

