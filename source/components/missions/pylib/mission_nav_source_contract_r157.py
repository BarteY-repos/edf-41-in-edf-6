"""R157: source-BVM Map(0/100) -> converted AC -> real mission RMPA anchors.

This is the source provenance needed BEFORE coupling 147 missions to the
collision-aware HKT router. It never treats a map.rmpa PvP point as an NPC
spawn, assumes a dynamic Map() has one map, or exports original coordinates.
Only a fully static source Map call may be certified against converted AC.
"""
from __future__ import annotations

from collections import Counter
import ast
import math
import re
import struct

import bvm41
import rmpa_legacy


SCHEMA='EDF41_R157_ORIGINAL_MISSION_MAP_BVM_AND_RMPA_NAV_SOURCE_CROSSWALK_V1'
MAP_NATIVE=(bvm41.OP_NAT0,100)
SOURCE_MAP_PATH=re.compile(r'(?i)^app:/map/([a-z0-9_]+)\.mac$')
AC_MAP_LINE=re.compile(r'(?m)^\s*Map\(\s*"([^"\r\n]+)"\s*,\s*"([^"\r\n]+)"\s*\)\s*;')
AC_ANY_MAP_LINE=re.compile(r'(?m)^\s*Map\s*\(')


class MissionNavSourceError(ValueError):
    pass


def canonical_original_maps(map_manifest_path):
    """Read the existing 16-map authority without importing heavy map tools."""
    tree=ast.parse(map_manifest_path.read_text(encoding='utf-8'))
    names=[]
    for node in tree.body:
        if isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name) and node.target.id=='MAPS':
            names=list(ast.literal_eval(node.value))
            break
    if len(names)!=16 or len(set(names))!=16:
        raise MissionNavSourceError('original 16-family map authority changed unexpectedly')
    return tuple(names)


def main_usercode_map_calls(source:str):
    """Extract ONLY actual statements from Main_usercode, not PreloadMap.

    The converter moves the source Map selection ahead of the rest of Main.
    This bounded lexer follows braces, quoted strings and line/block comments,
    preventing a brace in a comment or string from ending the scope early.
    """
    start=re.search(r'\bvoid\s+Main_usercode\s*\(\s*\)\s*\{',source)
    if start is None:return (),0
    at=start.end();level=1;state='code';begin=at
    while at<len(source) and level:
        c=source[at];n=source[at+1] if at+1<len(source) else ''
        if state=='code':
            if c=='"':state='string'
            elif c=="'":state='char'
            elif c=='/' and n=='/':state='line';at+=1
            elif c=='/' and n=='*':state='block';at+=1
            elif c=='{':level+=1
            elif c=='}':level-=1
        elif state in ('string','char'):
            if c=='\\':at+=1
            elif c==('"' if state=='string' else "'"):state='code'
        elif state=='line' and c=='\n':state='code'
        elif state=='block' and c=='*' and n=='/':state='code';at+=1
        at+=1
    if level:
        raise MissionNavSourceError('unterminated transpiled Main_usercode scope')
    body=source[begin:at-1]
    # Remove comments without stripping strings or changing line boundaries.
    # Otherwise an example Map(...) in a multiline comment could be mistaken
    # for an actual executable source statement.
    clean_body=[];state='code';at=0
    while at<len(body):
        c=body[at];n=body[at+1] if at+1<len(body) else ''
        if state=='code':
            if c=='/' and n=='/':state='line';clean_body.extend('  ');at+=2;continue
            if c=='/' and n=='*':state='block';clean_body.extend('  ');at+=2;continue
            if c=='"':state='string'
            elif c=="'":state='char'
            clean_body.append(c)
        elif state in ('string','char'):
            clean_body.append(c)
            if c=='\\' and n:
                at+=1;clean_body.append(body[at])
            elif c==('"' if state=='string' else "'"):state='code'
        else:
            if c=='\n':state='code' if state=='line' else state
            if state=='block' and c=='*' and n=='/':
                clean_body.extend('  ');at+=2;state='code';continue
            clean_body.append('\n' if c=='\n' else ' ')
        at+=1
    # Only the exact generated Map call counts; UpdateMap, PreloadMap and
    # string/comment references never create source map authority.
    stmts=[]
    for line in ''.join(clean_body).splitlines():
        if AC_ANY_MAP_LINE.match(line):
            matched=AC_MAP_LINE.match(line)
            stmts.append((matched.group(1),matched.group(2)) if matched else None)
    return tuple(stmts),len(stmts)


def _original_points(original_rmpa:bytes):
    source,_=rmpa_legacy.decode5(original_rmpa)
    # R131 already proves source-to-converted point identity and byte-exact
    # coordinates. Do not repeat that expensive conversion comparison here.
    orig=[]
    for sec in source['points']['list']:
        for entry in sec.get('sets',[]):
            for point in entry['items']:
                orig.append((point['name'],tuple(point['pos'])))
    by_name=Counter()
    invalid=0
    for name,pos in orig:
        by_name[name]+=1
        if (len(pos)!=4 or any(not isinstance(word,bytes) or len(word)!=4 for word in pos)):
            invalid+=1;continue
        xyz=(struct.unpack('>f',pos[0])[0],struct.unpack('>f',pos[1])[0],
             struct.unpack('>f',pos[2])[0])
        if any(not math.isfinite(x) for x in xyz):invalid+=1
    return len(orig),by_name,invalid


def _map_site(program_bytes):
    prog=bvm41.parse(program_bytes)
    all_sites={(fn.name,pc) for fn in prog.funcs for pc,ins in enumerate(fn.code)
               if (ins.op,ins.v)==MAP_NATIVE}
    try:
        reached=bvm41.native_calls(prog,{MAP_NATIVE})
    except ValueError:
        # Unknown source stack predecessor: cannot claim its argument value.
        reached=[]
    proven={(name,pc) for name,pc,_,_ in reached}
    literal=None
    if len(all_sites)==1 and proven==all_sites and len(reached)==1 and reached[0][0]=='Main':
        args=reached[0][3]
        if len(args)==2 and all(len(arg.values)==1 and arg.s is not None for arg in args):
            path,weather=(arg.s for arg in args)
            if SOURCE_MAP_PATH.fullmatch(path):literal=(path,weather)
    return len(all_sites),len(proven),literal


def inspect(original_bvm:bytes,converted_bvm:bytes,original_rmpa:bytes,
            ac_source:str,friend_contract:dict,*,canonical_map_names=()):
    """One mission's original map and friend-spawn spatial NAV input contract.

    If static Map(0/100) is proven, the generated AC Main_usercode MUST match
    the source native Map arguments. An absent/dynamic map stays visibly open.
    The path alone never proves world pose, NPC surface support or gameplay.
    """
    if friend_contract.get('status')!='PASS_POINT_CONVERSION_IDENTITY':
        raise MissionNavSourceError('R131 source mission RMPA identity preflight did not pass')
    raw_sites,raw_reached,raw_literal=_map_site(original_bvm)
    converted_sites,converted_reached,converted_literal=_map_site(converted_bvm)
    if raw_literal is not None and converted_literal is not None and raw_literal!=converted_literal:
        raise MissionNavSourceError('original BVM Map native 0/100 changed during EDF4.1-to-EDF5 BVM conversion')
    source_qualified=raw_literal is not None and raw_literal==converted_literal
    path,weather=raw_literal if source_qualified else (None,None)
    map_name=SOURCE_MAP_PATH.fullmatch(path).group(1).upper() if source_qualified else None
    ac_calls,ac_count=main_usercode_map_calls(ac_source)
    if source_qualified:
        if ac_calls!=((path,weather),):
            raise MissionNavSourceError('source BVM Map native 0/100 differs from generated Main_usercode Map()')
        map_status='STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC'
    else:
        map_status='UNQUALIFIED_SOURCE_MAP_DYNAMIC_ABSENT_OR_MULTISITE'
    total,point_names,invalid=_original_points(original_rmpa)
    static_friends=set();ambiguous=set();source_missing=set();dynamic=0
    for call in friend_contract.get('calls',[]):
        names=call.get('source_literal_points',[])
        unresolved=call.get('unresolved_dynamic_path') or len(names)!=1
        if unresolved:
            dynamic+=1
        for name in names:
            if point_names[name]==1 and not unresolved:
                static_friends.add(name)
            elif point_names[name]>1:ambiguous.add(name)
            elif point_names[name]==0:source_missing.add(name)
    known={n.upper() for n in canonical_map_names}
    return {
        'schema':SCHEMA,
        'original_BVM_Map_native_0_100_sites_total':raw_sites,
        'original_BVM_Map_native_sites_stack_walk_proven':raw_reached,
        'converted_BVM_Map_native_0_100_sites_total':converted_sites,
        'converted_BVM_Map_native_sites_stack_walk_proven':converted_reached,
        'source_map_status':map_status,
        'source_map_path':path if source_qualified else None,
        'source_map_name':map_name if source_qualified else None,
        'source_weather_literal':weather if source_qualified else None,
        'source_map_is_one_of_canonical_16_original_families':map_name in known if source_qualified else None,
        'generated_Main_usercode_Map_statement_count':ac_count,
        'source_original_mission_RMPA_named_points':total,
        'source_original_mission_RMPA_unique_point_names':sum(n==1 for n in point_names.values()),
        'source_original_mission_RMPA_duplicated_point_names':sum(n>1 for n in point_names.values()),
        'source_original_RMPA_points_without_finite_XYZ':invalid,
        'source_static_friend_spawns_uniquely_matching_mission_RMPA':sorted(static_friends),
        'source_friend_spawns_ambiguous_in_original_mission_RMPA':sorted(ambiguous),
        'source_friend_spawn_literals_absent_from_original_mission_RMPA':sorted(source_missing),
        'source_friend_calls_with_unqualified_dynamic_point_name':dynamic,
        'source_friend_native_sites_not_proven_by_stack_walk':friend_contract.get('friend_native_sites_not_proven_by_stack_walk',0),
        'source_original_RMPA_point_identity_and_float32_bytes_preserved':True,
        'source_point_original_XYZ_exposed':False,
        'original_map_rmpa_PvP_points_automatically_used_as_mission_spawns':False,
        'source_nav_geometry_actor_pose_and_gameplay_qualified':False,
        'source_mission_map_and_RMPA_ready_for_native_HKT_probe':bool(
            source_qualified and map_name in known and static_friends and
            not invalid and not ambiguous and not dynamic and
            not source_missing and not friend_contract.get('friend_native_sites_not_proven_by_stack_walk',0)),
    }
