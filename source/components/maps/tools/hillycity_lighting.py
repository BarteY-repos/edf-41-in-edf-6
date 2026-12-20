"""Opt-in weather calibration pilot for source HillyCity evening."""
from pathlib import Path
import sys,copy
here=Path(__file__).resolve().parent
for part in ('maps','missions','objects','audio'):
    sys.path.insert(0,str(here.parents[1]/part/'pylib'))
import dsgo,bigmap,source_weather_mae_b02 as sw

def require(test):
    if not test:raise ValueError('Unexpected weather data')

def scene(raw):
    (name,rmpa),(_,data)=bigmap.Marc.parse(raw).files
    sw.verify_source_mae(raw,name,sw.sha(rmpa),weather='evening')
    return dsgo.parse(data).root.get('evening').data

def build(raw):
    require(sw.sha(raw)=='82070b8811692bd50e53e43787f584f7e9f91bdbeeb3b77ca458d3ba22cfa1b0')
    blob=scene(raw)
    doc=dsgo.parse(blob)
    require(dsgo.write(doc)==blob and raw.count(blob)==1)
    expected=copy.deepcopy(dsgo.to_py(doc.root))
    # NW_DANTI01 and NW_DANTI601 evening bloom. Keep source hue, light direction,
    # ambient and adaptation speed. Multipliers below are pilot choices.
    changes={('_highBloom',):[.2,2.2,1.,.1],('_lowBloom',):[.15,2.2,0.,.4],
             ('_lights',0,0):[round(x*.85,6) for x in expected['_lights'][0][0]],
             ('_lights',0,1):[round(x*.55,6) for x in expected['_lights'][0][1]],
             ('_sky',0):[round(x/1.2,6) for x in expected['_sky'][0]],
             ('_tone',):[.39]+expected['_tone'][1:]}
    for path,values in changes.items():
        node=doc.root.get(path[0])
        check=expected[path[0]]
        for k in path[1:]:
            node=node.items[k]
            check=check[k]
        print(path,check,'->',values)
        node.items[:]=values
        check[:]=values
    new=dsgo.write(doc)
    require(len(new)==len(blob))
    out=raw.replace(blob,new)
    require(dsgo.to_py(dsgo.parse(scene(out)).root)==expected)
    require(out.replace(new,blob)==raw)
    return out

if __name__=='__main__':
    data=build(Path(sys.argv[1]).read_bytes())
    Path(sys.argv[2]).write_bytes(data)
    print(sw.sha(data))
