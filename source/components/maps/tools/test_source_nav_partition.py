import unittest
import numpy as np
from source_nav_partition import area,partition,prism,surface_planes


class TestPartition(unittest.TestCase):
    def setUp(self):
        self.face=np.array([[0,0,0],[4,2,0],[0,0,4]],float)

    def test_overlap_and_layers(self):
        patches=partition(self.face,[('s',[(1,0,0,-2)]),('o',[(0,0,1,-2)])])
        self.assertEqual({p.labels:area(p.vertices) for p in patches},
                         {frozenset(['s','o']):4.,frozenset(['s']):2.,frozenset(['o']):2.})
        for patch in patches:
            for x,y,z in patch.vertices:
                self.assertAlmostEqual(x/2,y)

    def test_partial_height(self):
        floor=self.face.copy()
        floor[:,1]=1.
        for vertices in (floor,floor[::-1]):
            patches=partition(self.face,[(7,surface_planes(vertices,0.,.5))])
            self.assertAlmostEqual(sum(area(p.vertices) for p in patches if p.labels),2.5)

    def test_repeated_geometry(self):
        planes=surface_planes(self.face,0.,.2)
        p=partition(self.face,[(1,planes),(1,planes),(2,surface_planes(self.face+[0,4,0],0.,.2))])
        self.assertEqual(len(p),1)
        self.assertEqual(p[0].labels,{1})

    def test_boundary_and_degenerate(self):
        p=partition(self.face,[(1,[(1,0,0,0)])])
        self.assertEqual(len(p),1)
        self.assertFalse(p[0].labels)
        for tri in [self.face*0,self.face*np.nan]:
            with self.assertRaises(ValueError):partition(tri,[])
            with self.assertRaises(ValueError):surface_planes(tri,0,1)

    def test_solid_spanning_whole_clearance(self):
        pts=np.indices((2,2,2)).reshape(3,-1).T*[1,12,1]+[.5,-4,.5]
        patches=partition(self.face,[(11,prism(pts,.2,2.))])
        self.assertAlmostEqual(sum(area(p.vertices) for p in patches if p.labels),1.)

    def test_random_oblique_contacts(self):
        rng=np.random.default_rng(4116)
        for _ in range(120):
            surface=rng.normal(size=(3,3))*2+1
            a=surface_planes(surface,-.1,.2)
            b=prism(surface,-.1,.2)
            def covered(planes):
                return sum(area(p.vertices) for p in partition(self.face,[(1,planes)]) if p.labels)
            self.assertAlmostEqual(covered(a),covered(b),places=8)


class TestRefine(unittest.TestCase):
    def setUp(self):
        self.faces={3:((0,0,0),(0,0,1),(1,0,1)),4:((0,0,0),(1,0,1),(1,0,0))}
        self.twins={(3,2):(4,0),(4,0):(3,2)}
        self.splits={3:partition(self.faces[3],[('a',[(1,0,0,-.5)]),('b',[(0,0,1,-.75)])])}

    def test_explicit_twin(self):
        from source_nav_refine import refine
        out=refine(self.faces,self.splits,self.twins)
        self.assertEqual(set(out),{3,4})
        for i,kids in out.items():
            self.assertAlmostEqual(sum(area(k.vertices) for k in kids),.5)
            self.assertIn((.5,0,.5),{p for k in kids for p in k.vertices})
        self.assertEqual(set(refine(self.faces,self.splits,{})),{3})

    def test_reject_stale_and_one_way(self):
        from source_nav_refine import refine
        with self.assertRaises(ValueError):refine(self.faces,self.splits,{(3,2):(4,0)})
        self.faces[4]=self.faces[3]
        with self.assertRaises(ValueError):refine(self.faces,self.splits,self.twins)

    def test_small_cut_default_preserves(self):
        planes=[('a',[(1,0,0,-.00001)])]
        self.assertEqual(len(partition(self.faces[3],planes)),2)
        self.assertEqual(len(partition(self.faces[3],planes,snap=.001)),1)


if __name__=='__main__':
    unittest.main()
