"""Exercise multi-tile planning, structural readback and rejection paths without building game files."""
from pathlib import Path
from dataclasses import replace
from copy import deepcopy
import sys
import unittest
from unittest.mock import patch

P = Path.cwd()
backend=P/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps'
sys.path[1:1]=[str(backend/'nav_backend'),str(backend/'backend'),str(P/'source/components/maps/pylib'),
               str(P/'upstream_nav_2026_12_10'),str(P/'reference_r338/components/maps/backend')]
from active_nav_multitile import bind_source,tile_key
from fresh_navmesh_ir import build_fresh_navmesh_ir
from fresh_navmesh_streaming_auto import build_auto_streaming
from fresh_navmesh_multitile_bundle import prepare_tiles,verify_tile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pylib"))
from source_nav_state import state_pair
from source_nav_groups import support
import numpy as np


class Tests(unittest.TestCase):
    def setUp(self):
        irs=[build_fresh_navmesh_ir([(x,0,0),(x,0,1),(x+1,0,1),(x+1,0,0)],[(2,3,0),(1,2,0)]) for x in (0,1)]
        self.top=build_auto_streaming(irs,workers=1)
        self.tiles=self.top.tiles
        self.src=dict(map='test',profile='HUMAN',placement_count=8,
                      reserved_mapb=[0,4],owners=[[6,1,1.3],[2,2,3.7]],retained_faces=[[6,None,0]],
                      tiles=[dict(uid=t.uid,ordered_ir_sha256=tile_key(t),faces=f)
                             for t,f in zip(self.tiles, [[[6,2,2],[None,None,0]],[[None,2,1],[6,None,1]]])])

    def bind(self):
        return bind_source(self.src,'test','NAVMESH_H',8,self.tiles)

    def test_plan(self):
        self.assertEqual(len(self.top.seams),1)
        plan=self.bind()
        self.assertEqual(plan.a_links,(65535,65535,2,65535,65535,65535,4))
        self.assertEqual(tuple(plan.rows[i] for tile in plan.indices for i in tile),
                         ((4,2,2),(0,0,0),(0,2,1),(4,0,1)))
        self.assertIn((4,0,0),plan.rows)
        self.assertIn((2,0,0),plan.rows)
        self.assertEqual(plan.b_records[1],(0,0.))
        self.assertEqual(plan.b_records[3],(0,0.))
        self.assertEqual(plan.rows[0],(65535,)*3)
        self.assertEqual(plan.rows,tuple(sorted(plan.rows,key=lambda r:r[::-1],reverse=True)))
        self.assertEqual(tuple(t.source_c_face_indices for t in prepare_tiles(self.tiles,8,plan,False)),plan.indices)

    def test_reservations(self):
        for invalid in ([2],[6],[0,0],[-1],[8],[True],None):
            self.src['reserved_mapb']=invalid
            with self.assertRaises(ValueError): self.bind()
        del self.src['reserved_mapb']
        with self.assertRaises(ValueError): self.bind()

    def test_trailing_reservation(self):
        self.src['reserved_mapb']=[0,4,7]
        plan=self.bind()
        self.assertEqual(len(plan.a_links),8)
        self.assertEqual(len(plan.b_records),5)
        self.assertEqual(plan.a_links[-1],65535)
        with self.assertRaises(ValueError): prepare_tiles(self.tiles,9,plan,False)

    def test_no_active_rows(self):
        from active_nav_multitile import plan_owners
        self.assertEqual(plan_owners(9,[],[1,3]),((65535,)*4,((0,0.),)))
        self.assertEqual(plan_owners(9,[],[]),((65535,),((0,0.),)))

    def test_slot_sources(self):
        from source_nav_layout import slot_states
        self.assertEqual(slot_states('field.shfb',3,None,False,False),(0,0))
        self.assertEqual(slot_states('water.mdx',10,None,True,False),(0,0))
        self.assertEqual(slot_states('sign.mosb',6,None,True,True),(2,0))
        self.assertEqual(slot_states('sign.mosb',6,None,True,False),(2,None))
        self.assertEqual(slot_states('house.mosb',1,None,True,True),(1,1))
        self.assertEqual(slot_states('none.mdx',1,None,False,False),(None,None))

    def test_layout_guard(self):
        from source_nav_layout import verify_layout
        self.src.update(mac_sha256='mac',mad_sha256='mad')
        spec=dict(counts=dict(placements=8),reserved_mapb=[0,4],states=[[2,2],[6,1]])
        report=dict(maps=dict(test=dict(mac_sha256='mac',mad_sha256='mad',profiles=dict(HUMAN=spec))))
        verify_layout(self.src,report)
        for key,value in [('placement_count',7),('reserved_mapb',[4]),('owners',[[2,2,4.0]]),('mac_sha256','bad')]:
            with self.assertRaises(ValueError): verify_layout({**self.src,key:value},report)

    def test_uniform_seeds(self):
        for tile in self.src['tiles']:
            for face in tile['faces']: face[2]=1
        plan=self.bind()
        for owner in (0,2,4):
            for cost in (0,1):
                self.assertIn((owner,0,cost),plan.rows)
        self.assertFalse(any(row[0] in (1,3) for row in plan.rows))

    def test_neutral(self):
        self.assertIs(prepare_tiles(self.tiles,8,None,True),self.tiles)
        with self.assertRaises(ValueError): prepare_tiles(self.tiles,8,self.bind(),True)
        with self.assertRaises(ValueError): prepare_tiles(prepare_tiles(self.tiles,8,self.bind(),False),8,None,True)

    def test_bridge(self):
        from active_nav_multitile import bind_valley_support
        s=self.src
        s['map']='SK_VALLEY01'
        s['tiles'][0]['faces'][0]=['bridge_pending',2,2]
        check=dict(pass_geometry=True,lost_support_owner=311,lower_protected_from_owner=311,
                   upper_crossing_after_excluding_proven_lost_support=[],upper_crossing_existing_edges=[[0,0]],
                   lower_crossing_existing_edges_clear_of_both_bridge_meshes=[[1,0]],lost_support=[[0,0]],
                   tile_order=[[t.uid,2,tile_key(t)] for t in self.tiles])
        report=dict(map=s['map'],variants={'HUMAN':dict(geometry_check=check)})
        self.assertEqual(bind_valley_support(s,report)['tiles'][0]['faces'][0],(311,2,2))
        for row in ([None,311,0],[311,None,2]):
            s['tiles'][1]['faces'][0]=row
            with self.assertRaises(ValueError): bind_valley_support(s,report)
        check['tile_order'].reverse()
        with self.assertRaises(ValueError): bind_valley_support(s,report)

    def test_bad_face(self):
        for row in ([None,None,None],[True,2,1],[6,2,3],[6,7,0],[6],[None,2,False]):
            self.src['tiles'][0]['faces'][0]=row
            with self.assertRaises(ValueError): self.bind()

    def test_bad_owner(self):
        for extra in ([6,1,1],[4,2,float('nan')],[3,0,0],[8,1,0],[0,True,0]):
            self.src['owners'].append(extra)
            with self.assertRaises(ValueError): self.bind()
            self.src['owners'].pop()

    def test_bad_order(self):
        with self.assertRaises(ValueError): prepare_tiles(self.tiles[::-1],8,self.bind(),False)
        self.src['tiles'].reverse()
        with self.assertRaises(ValueError): self.bind()
        self.src['tiles'].reverse()
        self.src['tiles'][1]['ordered_ir_sha256']=tile_key(self.tiles[0])
        with self.assertRaises(ValueError): self.bind()

    def test_partial(self):
        self.src['tiles'][0]['faces'].pop()
        with self.assertRaises(ValueError): self.bind()

    def test_profiles(self):
        self.src['profile']='BIG'
        with self.assertRaises(ValueError): self.bind()
        with self.assertRaises(ValueError):bind_source(self.src,'test','NAVMESH',8,self.tiles)
        self.src['owners']=[[6,1,1.3],[2,1,3.7]]
        with self.assertRaises(ValueError):bind_source(self.src,'test','NAVMESH',8,self.tiles)
        for t in self.src['tiles']:
            t['faces']=[[None,2,1],[None,6,2]]
        self.assertEqual(len(bind_source(self.src,'test','NAVMESH',8,self.tiles).indices),2)

    def test_swapped_roles(self):
        for row in ([2,None,0],[None,6,1],[6,6,1],[2,6,2]):
            self.src['tiles'][0]['faces'][0]=row
            with self.assertRaises(ValueError):self.bind()

    def test_native_profile_census(self):
        import json
        from active_nav_multitile import validate_live_pair
        d=json.loads((P/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_COST_AND_ROLE_VALIDATION.json').read_bytes())
        self.assertEqual(len(d),100)
        for filename,profile in d.items():
            for pair in profile['state_pairs']:
                validate_live_pair('HUMAN' if filename.endswith('NAVMESH_H.NVMD') else 'BIG',tuple(map(int,pair.split(','))))
        with self.assertRaises(ValueError):validate_live_pair('BIG',(1,0))
        validate_live_pair('BIG',(1,0),True)

    def test_five_buildings(self):
        from active_nav_multitile import plan_owners
        from active_nvmd_face_bindings import FaceBinding,plan_face_bindings
        from active_nav_multitile import validate_live_pair
        links,records=plan_owners(7,[(i,1,12+i) for i in range(1,6)],[0])
        for profile in ('HUMAN','BIG'):
            faces=[FaceBinding(i,None,1) if profile=='HUMAN' else FaceBinding(None,i,1) for i in range(1,6)]
            plan=plan_face_bindings(links,records,faces+[FaceBinding(None,None,1)])
            rows=[plan.rows[j] for j in plan.face_indices]
            for s,o,_ in rows:validate_live_pair(profile,(records[s][0],records[o][0]))
            for bits in range(32):
                destroyed={links[i+1] for i in range(5) if bits & 1<<i}
                changed=[bool({s,o}&destroyed) for s,o,_ in rows]
                self.assertEqual(changed,[bool(bits & 1<<i) for i in range(5)]+[False])

    def test_readback(self):
        plan=self.bind()
        for t in prepare_tiles(self.tiles,8,plan,False):
            nav=dict(faceData=list(t.source_c_face_indices),vertices=list(t.ir.vertices),edgeData=[0]*6,
                     faces=[dict(startEdgeIndex=3*i,numEdges=3,clusterIndex=k) for i,k in enumerate(t.cluster_indices)],
                     edges=[dict(a=e.start,b=e.end) for e in t.ir.half_edges])
            self.assertEqual(verify_tile(t,nav,len(plan.rows)),2)
            for key in ('faceData','vertices','edges','faces'):
                bad=deepcopy(nav)
                bad[key].reverse()
                with self.assertRaises(AssertionError): verify_tile(t,bad,len(plan.rows))

    def test_source_geometry(self):
        d=np.array([0.,1.,0.])
        box=dict(halfExtents=[2.,4.,5.],radius=0.1)
        box['$class']='hkpBoxShape'
        self.assertAlmostEqual(support(box)(d),4.1)
        self.assertAlmostEqual(support({'$class':'hkpSphereShape','radius':1.25})(d),1.25)

    def test_policy(self):
        for cat,fence,expected in [(1,-1,(1,1)),(4,-1,(2,0)),(1,1,(2,0)),(3,3,(1,0)),(1,0,(0,0))]:
            self.assertEqual(state_pair(cat,fence,True),expected)
            self.assertEqual(state_pair(cat,fence,False),(0,0))

    def test_no_export_on_stale_input(self):
        import audit_source_nav_recast_full_sk as gen
        self.src['tiles'][0]['faces'].clear()
        with patch.object(gen,'plan_topology',return_value=(self.top,0)), \
             patch('fresh_navmesh_multitile_bundle.build_multitile_structural') as hkt, \
             patch('fresh_navmesh_multitile_bundle.build_explicit_modifier_nvmd') as nvmd:
            with self.assertRaises(ValueError):
                gen.serialize(None,'test','NAVMESH_H',None,8,1,active_source=self.src)
            hkt.assert_not_called()
            nvmd.assert_not_called()


if __name__=='__main__': unittest.main(verbosity=2)


