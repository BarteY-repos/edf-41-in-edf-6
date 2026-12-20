import unittest
import weather_probe as wp
import numpy as np
import json

class TestWeatherProbe(unittest.TestCase):
    def test_base_binding(self):
        item=wp.mdb.RabFile('ig_env_example.dds',0,0,wp.mdb.cmpl_compress(b'original'))
        wp.replace_probe(item,b'DDS test')
        self.assertEqual((item.name,item.folder,item.flag,item.stored[:4],item.data),
                         ('ig_env_example.dds',0,0,b'CMPL',b'DDS test'))
        item.flag=1
        with self.assertRaises(ValueError):
            wp.replace_probe(item,b'DDS test')

    def test_faces(self):
        pixels=np.arange(6*16**2).reshape(6,16,16)
        np.testing.assert_array_equal(wp.sample(pixels,wp.directions(16,pixels.ravel())),pixels.ravel())

    def test_profiles(self):
        profile=json.loads((wp.here/'weather_probe_profile.json').read_text())
        self.assertEqual(tuple(profile['edges']),wp.EDGES)
        for label,sizes in [('hd',wp.SIZES[1:]),('lod',wp.LOW)]:
            self.assertEqual(set(profile[label]),set(map(str,sizes)))
            for weights in profile[label].values():
                self.assertAlmostEqual(sum(weights),1.)
                self.assertGreaterEqual(min(weights),0.)
                self.assertEqual(len(weights),len(wp.EDGES))
        self.assertNotEqual(profile['hd']['32'],profile['lod']['32'])

    def test_constant(self):
        a=np.full((6,16,16,3),.375,dtype='f')
        out=wp.filtered(a,2,[1/len(wp.EDGES)]*len(wp.EDGES))
        np.testing.assert_allclose(out,.375,atol=1e-5)

    def test_face_mip_order(self):
        levels=[np.broadcast_to((np.arange(6)[:,None,None,None]+i+1)*.07,(6,n,n,3)) for i,n in enumerate(wp.LOW)]
        for actual,expected in zip(wp.native(wp.encode(levels),wp.LOW,0),levels):
            np.testing.assert_allclose(actual,expected,atol=.015)
if __name__=='__main__':unittest.main()

