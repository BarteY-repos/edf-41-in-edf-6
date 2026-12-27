import unittest
import numpy as np
from source_nav_pieces import pieces
from source_nav_stream import surfaces,classify,has_deck
from types import SimpleNamespace as Obj

class Stream(unittest.TestCase):
    def test_sphere(self):
        solid,p=next(pieces({'$class':'hkpSphereShape','radius':.1},'registered'))
        t=surfaces(p,solid)
        n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
        self.assertTrue(np.all(np.sum(n*t[:,0],axis=1)/np.linalg.norm(n,axis=1)>=.1-1.e-10))
        self.assertLessEqual(np.linalg.norm(p,axis=1).max(),.101)
    def test_sheet(self):
        solid,p=next(pieces({'$class':'hkpBoxShape','halfExtents':[4,.6,0]},'registered'))
        self.assertFalse(solid)
        self.assertEqual(len(p),4)
        self.assertEqual(len(surfaces(np.unique(p.reshape(-1,3),axis=0),True)),4)
        self.assertTrue((p[:,:,2]==0).all())
    def test_profiles(self):
        t=np.array([[[0.,0.,0.],[0.,0.,1.],[1.,0.,1.]]])
        self.assertTrue(classify(t,0,1,'HUMAN')['conditional_support'][0])
        self.assertTrue(classify(t,0,2,'HUMAN')['conditional_obstruction'][0])
        self.assertTrue(classify(t,0,1,'BIG')['conditional_obstruction'][0])
        self.assertTrue(classify(t,0,0,'BIG')['plain_surface'][0])
        self.assertFalse(classify(t,-20,1,'HUMAN')['conditional_support'][0])
        self.assertTrue(classify(t,-20,1,'BIG',True)['conditional_support'][0])
        with self.assertRaises(ValueError):classify(t,0,2,'BIG')
        with self.assertRaises(ValueError):classify(t,0,0,'BIG',True)
    def test_decks(self):
        road,house=Obj(index=50,asset='NW_Sat_LargeBridgeKb.mosb'),Obj(index=50,asset='nw_sat_highwayst1.mosb')
        self.assertTrue(has_deck('NW_KASENJIKI01',road,'HUMAN'))
        self.assertFalse(has_deck('NW_KASENJIKI01',road,'BIG'))
        self.assertFalse(has_deck('NW_KASENJIKI01',house,'HUMAN'))
        self.assertFalse(has_deck('NW_SOUKOGAI01',road,'HUMAN'))
        valley=Obj(index=311,asset='sk_valleybridge1.mdx')
        self.assertTrue(all(has_deck('SK_VALLEY01',valley,p) for p in ('HUMAN','BIG')))
        self.assertFalse(has_deck('SK_VALLEY01',road,'HUMAN'))
if __name__=='__main__':unittest.main()

