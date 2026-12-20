import unittest
import numpy as np
from source_nav_planes import outer_vertices


class PlaneTests(unittest.TestCase):
    def setUp(self):
        self.core = np.indices((2,2,2)).reshape(3,-1).T * 2. - 1
        self.faces = np.column_stack((np.vstack((np.eye(3),-np.eye(3))),-np.ones(6)))

    def test_project_diagonal(self):
        result = outer_vertices(self.faces,self.core,0.25)
        self.assertAlmostEqual(max(result @ np.ones(3)),3.75)

    def test_existing_outer(self):
        self.faces[:,3] -= 0.25
        result = outer_vertices(self.faces,self.core,0.)
        np.testing.assert_allclose(abs(result),1.25)

    def test_bad_planes(self):
        for planes in (self.faces[:3],self.faces*2,self.faces*np.nan,-self.faces):
            with self.assertRaises(ValueError):
                outer_vertices(planes,self.core,0.1)


if __name__ == '__main__':
    unittest.main()
