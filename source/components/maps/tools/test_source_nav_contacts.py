import unittest
import numpy as np
from source_nav_contacts import vertical_hits


class Contacts(unittest.TestCase):
    def setUp(self):
        self.a=np.array([[0,0,0],[1,1,0],[0,0,1]],float)

    def test_stack_and_boundaries(self):
        tris=[self.a, self.a+[0,3,0], self.a[::-1]]
        points=[[.5,.5,.5],[.5,3.5,.25],[.9,.9,.9],[0,0,0]]
        hits={(int(i),int(j)) for f,t,_ in vertical_hits(points,tris,0.01) for i,j in zip(f,t)}
        self.assertEqual(hits,{(0,0),(0,2),(1,1),(3,0),(3,2)})

    def test_several_materials(self):
        hits=list(vertical_hits([[.25,.25,.25]],[self.a,self.a+[0,.125,0]],.125))
        self.assertEqual(sum(len(x[0]) for x in hits),2)
        self.assertEqual(sorted(np.concatenate([x[2] for x in hits])),[-.125,0])

    def test_vertical_wall(self):
        self.assertFalse(list(vertical_hits([[0,0,0]],[[[0,0,0],[0,1,0],[1,1,0]]],1)))

    def test_invalid_input(self):
        for tol in (-1,np.nan):
            with self.assertRaises(ValueError):
                list(vertical_hits([[0,0,0]],[self.a],tol))


if __name__=='__main__':
    unittest.main()
