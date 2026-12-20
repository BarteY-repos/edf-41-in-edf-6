"""Standard post-conversion step for EDF4.1 map RABs only. Generates private SGO aliases."""
import collections,hashlib,json,re,sys
from pathlib import Path
here=Path(__file__).resolve().parent
for part in ('audio','objects','maps'):
    sys.path.insert(0,str(here.parents[1]/part/'pylib'))
import mdb,rootcpk,edf41src

def require(ok,msg):
    if not ok:raise ValueError(msg)

def sha(b):return hashlib.sha256(b).hexdigest()

class MaterialRules:
    def __init__(self,game,namespace,*,original=None,prepared=None):
        require(re.fullmatch('[A-Z0-9]{7}_',namespace),'expected 7 character namespace + underscore')
        self.namespace=namespace
        self.rules=json.loads((here/'material_rules.json').read_text())
        self.prepared=prepared
        self.original=None if prepared is not None else rootcpk.Game(str(original or edf41src.find()),'DX11.cpk')
        self.game=None if prepared is not None else rootcpk.Game(str(game),'DX11.cpk')
        self.shaders={}
        self.count=collections.Counter()
        self.matte=collections.Counter()

    def prepare(self,name):
        if not name:return ''
        key=name.upper()
        require(key in self.rules,('unreviewed map material',key))
        rule=self.rules[key]
        if not rule['rules']:return name
        alias=self.namespace+key.removeprefix('SND_MAP_')
        if self.prepared is not None:
            payload=self.prepared[alias]
            require(sha(payload)==rule['out'],('incorrect staged shader',alias))
            self.shaders[alias]=payload
            return alias
        if alias not in self.shaders:
            source=self.original.read('SHADER/DX11',key+'.SGO')
            b=self.game.read('SHADER/DX11',key+'.SGO')
            require(sha(source)==rule['source'] and sha(b)==rule['stock'],('shader version mismatch',key))
            out=bytearray(b)
            for i,v in rule['changes']:out[i]=v
            require(sha(out)==rule['out'],('incorrect patch',key))
            require(('SHADER/DX11',alias+'.SGO') not in self.game.cpk.index,alias)
            self.shaders[alias]=bytes(out)
        return alias

    def model(self,raw):
        model=mdb.mdb_read(raw)
        changed=False
        for mat in model.materials:
            key=mat.shader.upper()
            self.count[key]+=1
            alias=self.prepare(mat.shader)
            if alias==mat.shader:continue
            mat.shader=alias
            changed=True
            # 4.1 writes zero reflection for these materials. When S=0, the
            # Phong exponent was inert. A zero exponent gives EDF6 roughness 1.
            if key in ('SND_MAP_SIMPLE_CLIP','SND_MAP_FIELD_BASIC'):
                params={p.name:p for p in mat.params}
                if ('specular_color' in params and 'specular_pow' in params and
                    not any(params['specular_color'].value[:3]) and params['specular_pow'].value[0]!=0):
                    params['specular_pow'].value[0]=0.
                    self.matte[key]+=1
        if not changed:return raw
        out=mdb.mdb_write(model)
        require(mdb.mdb_read(out)==model,'MDB round trip')
        return out

    def convert(self,data):
        arc=mdb.rab_read(data)
        for f in arc.files:
            if not f.name.lower().endswith('.mdb'):continue
            raw=f.data
            out=self.model(raw)
            if out==raw:continue
            f.stored=mdb.cmpl_compress(out) if f.stored.startswith(b'CMPL') else out
            require(f.data==out,f.name)
        result=mdb.rab_write(arc)
        require(mdb.rab_read(result)==arc,'RAB round trip')
        return result

    def stage(self,src,dest,name):
        require(re.fullmatch('[A-Z0-9_]+',name),name)
        out=self.convert(src.read_bytes())
        files={dest/'MAP'/(name+'.RAB'):out}
        files.update({dest/'SHADER/DX11'/(alias+'.SGO'):b for alias,b in self.shaders.items()})
        for path,b in files.items():
            require(not path.exists() or sha(path.read_bytes())==sha(b),('existing asset',path))
        for path,b in files.items():
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():path.write_bytes(b)
        print(dict(self.count),dict(self.matte),len(self.shaders))

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('game','converted_rab','stage_override','map_name','namespace'):parser.add_argument(key)
    a=parser.parse_args()
    MaterialRules(a.game,a.namespace).stage(Path(a.converted_rab),Path(a.stage_override),a.map_name)


