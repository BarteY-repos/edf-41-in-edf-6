import unittest
from types import SimpleNamespace
import numpy as np
from source_nav_cloud import projection_cloud

class TestCloud(unittest.TestCase):
    def setUp(self):
        self.cms=SimpleNamespace(shared_positions=lambda:np.array([[2,1,1]]),
            packed_positions=lambda s:np.array([[0,1,0],[1,1,1]]),
            sections=[SimpleNamespace(first_prim=0,num_prims=2,num_packed=2,first_shared=0)],
            prims=np.array([[0,1,2,2],[222,173,222,173]]),svi=[0])
    def test_marker(self):
        points,padding=projection_cloud(self.cms)
        self.assertEqual(padding,[1])
        self.assertEqual(len(points),3)
    def test_bad_index(self):
        self.cms.prims[1,2]=3
        with self.assertRaises(ValueError):projection_cloud(self.cms)
    def test_unused_packed(self):
        self.cms.prims[0,0]=1
        with self.assertRaises(ValueError):projection_cloud(self.cms)
    def test_unused_shared(self):
        self.cms.prims[0,2:]=1
        with self.assertRaises(ValueError):projection_cloud(self.cms)
if __name__=='__main__':unittest.main()

