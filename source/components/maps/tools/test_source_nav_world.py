import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
from source_nav_world import world

class WorldTests(unittest.TestCase):
    def blocks(self,missing=None):
        objs=[SimpleNamespace(index=i,position=(0,0,0),asset='house.mdx') for i in range(7)]
        layouts={'HUMAN':dict(states=[(i,1) for i in range(1,6)]+[(6,2)]),
                 'BIG':dict(states=[(i,1) for i in range(1,6)])}
        def resolve(obj):
            if obj.index==missing:return
            p=np.array([[[0.,0.,0.],[0.,0.,1.],[1.,0.,1.]]])+[obj.index,0,0]
            yield obj.index+10,SimpleNamespace(source_slot=obj.index+20),p
        with patch('source_nav_world.source_slots',return_value=layouts),patch('source_nav_world.source_blocks',return_value=resolve):
            return list(world('CITY',objs,None,None))

    def test_permanent(self):
        blocks=self.blocks()
        for profile in ('HUMAN','BIG'):
            self.assertEqual(len(blocks[0][profile].bake_input()),1)
        self.assertEqual(len(blocks[6]['HUMAN'].bake_input()),0)
        self.assertEqual(len(blocks[6]['BIG'].bake_input()),1)
    def test_separate_roles(self):
        blocks=self.blocks()
        for i in range(1,6):
            h,b=blocks[i]['HUMAN'],blocks[i]['BIG']
            self.assertTrue(h.masks['conditional_support'][0])
            self.assertEqual(len(h.bake_input()),1)
            self.assertTrue(b.masks['conditional_obstruction'][0])
            self.assertEqual(len(b.bake_input()),0)
            for x in h,b:
                self.assertEqual((x.placement,x.body,x.slot),(i,i+10,i+20))
    def test_missing(self):
        with self.assertRaises(ValueError):self.blocks(missing=4)
if __name__=='__main__':unittest.main()

