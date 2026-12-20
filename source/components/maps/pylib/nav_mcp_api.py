"""Accelerate the existing MCP sample sweep. Keep CPython hypot and double order."""
from array import array
import math
def mcp(a,b,boundaries,profile):
    import nav_mcp
    from fresh_navmesh_clearance import McpResult
    data=array('d')
    for w in boundaries:
        data.extend(w.a)
        data.extend(w.b)
    return McpResult(*nav_mcp.search(*a,*b,profile.ceiling,data,math.hypot))

