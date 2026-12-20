import unittest
from dataclasses import replace
import numpy as np
from source_nav_refine import refine
from source_nav_partition import partition
from source_nav_round import fit,check_links


class Rounding(unittest.TestCase):
    def setUp(self):
        self.faces={3:((1024.,0,0),(1024.,0,1),(1025.,0,1)),4:((1024.,0,0),(1025.,0,1),(1025.,0,0))}
        self.twins={(3,2):(4,0),(4,0):(3,2)}
        split=partition(self.faces[3],[('support',[(1,0,0,-1024.5)]),
                                      ('obstruction',[(1,0,0,-1024.50001)])])
        self.rows=refine(self.faces,{3:split},self.twins)

    def test_float32_and_links(self):
        out,stats=fit(self.faces,self.rows)
        self.assertGreater(stats['initial_invalid'],0)
        self.assertGreater(stats['initial_weld_collisions'],0)
        self.assertGreaterEqual(stats['min_area_m2'],1.e-8)
        self.assertLessEqual(stats['max_displacement_m'],.001)
        self.assertEqual(len(check_links(self.faces,self.rows,out,self.twins,1e-8)),1)
        self.assertEqual(out,fit(self.faces,self.rows)[0])
        for rows in out.values():
            for child in rows:
                self.assertTrue(np.array_equal(child.vertices,np.float32(child.vertices)))

    def test_tight_limit(self):
        with self.assertRaises(ValueError):fit(self.faces,self.rows,tolerance=1e-7)

    def test_crack_and_labels(self):
        for attr,value in [('labels',frozenset(['alien'])),('vertices',((1000.,0.,0.),)*3)]:
            out,_=fit(self.faces,self.rows)
            out[3]=(replace(out[3][0],**{attr:value}),)+out[3][1:]
            with self.assertRaises(ValueError):check_links(self.faces,self.rows,out,self.twins,1e-8)

    def test_frozen_parent(self):
        changed=dict(self.faces)
        changed[3]=((1024.000001,0,0),)+changed[3][1:]
        with self.assertRaises(ValueError):fit(changed,self.rows)

    def test_no_change(self):
        rows=refine(self.faces,{3:partition(self.faces[3],[])},{})
        out,stats=fit(self.faces,rows)
        self.assertEqual(out,rows)
        self.assertEqual(stats['corrected_vertices'],0)

if __name__=='__main__':unittest.main()

