"""Build hash-pinned map shader recipes from local EDF4.1/EDF6 installations.
Requires edf6-all-forces-main/pylib on PYTHONPATH for its DXBC checksum.
No game shader files are shipped. Validate each result on D3D11 WARP.
"""
import ctypes as c
from pathlib import Path
import struct,hashlib,sys,json
for part in ('audio','objects','maps'):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/part/'pylib'))
import edf41materials as dx
import rootcpk,edf41src,sgo

def require(cond,why):
    if not cond: raise ValueError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
def bits(v):return struct.unpack('<I',struct.pack('<f',v))[0]

def method(obj,idx,*args):
    vt=c.cast(obj,c.POINTER(c.POINTER(c.c_void_p))).contents
    return c.WINFUNCTYPE(c.c_long,c.c_void_p,*args)(vt[idx])
P=c.c_void_p
dev=P()
def validate(b):
    if not dev:
        hr=c.windll.d3d11.D3D11CreateDevice(None,5,None,0,None,0,7,c.byref(dev),None,None)
        require(hr==0,('WARP',hr))
    ps=P()
    hr=method(dev,15,P,c.c_size_t,P,P)(dev,b,len(b),None,c.byref(ps))
    require(hr==0,('CreatePixelShader',hex(hr&0xffffffff)))
    method(ps,2)(ps)

def shader(name,b):
    require(dx.dxbc_checksum(b)==b[4:20],name)
    off,size=dx._code(b)
    a=list(struct.unpack_from('<%dI'%(size//4),b,off))
    edits=[]
    forward=name in ('OBJECT_GLASS','BUILD_SIMPLE_ALPHA','WATER_TRANSPARENT')
    field=name in ('FIELD_BASIC','SIMPLE_CLIP')
    noenv=name.endswith('_NOENV')
    p=2
    while p<len(a):
        l=a[p]>>24&127
        require(l>0 and p+l<=len(a),name)
        q=a[p:p+l]
        op=q[0]&2047
        if forward:
            # One source DXT1 level. Keep the EDF6 cube index, UVs and alpha.
            if op==72 and q[1]==0x80000282 and q[-2:]==[0x10003a,0]:
                q[-2:]=[0x4001,0]
                edits.append('base mip')
            if name=='WATER_TRANSPARENT':
                if q==[0x7000038,0x100082,0,0x10000a,1,0x4001,bits(.2)]:
                    q[-1]=0
                    edits.append('no extra environment')
                if q==[0xa000032,0x1000e2,1,0x100e56,2,0x100906,4,0x80100906,0x41,3]:
                    q[3:5]=[0x4001,bits(1)]
                    edits.append('untinted cube')
            elif op==50 and q[1:6]==[0x100072,2,0x208006,2,4] and q[-5:]==[0x4002,bits(1),bits(1),bits(1),0]:
                # Neutralize metallic tint while preserving alpha and fog.
                q=[q[0]-(1<<24),*q[1:3],0x4001,0,*q[6:],0x0100003a]
                edits.append('untinted cube')
        elif not noenv:
            if name=='BUILD_WINDOW' and q==[0x9000037,0x100032,0,0x100aa6,0,0x100046,0,0x100046,1]:
                # 4.1 keeps frame/interior RGB mix but has one reflectance law.
                q[-1]=0
                edits.append('window reflectance')
            if not field and op==50 and q[1:3]==[0x102072,0]:
                # b + f*(1-b) -> b. Preserve the reflectance output itself.
                if name=='TEST_WAVE':
                    require(q[3:6]==[0x208006,2,2],q)
                    q=[q[0]-(1<<24),*q[1:3],0x4001,0,*q[6:],0x0100003a]
                else:
                    require(l==9 and q[3] in (0x100006,0x100ff6),q)
                    q[3:5]=[0x4001,0]
                edits.append('base RGB')
            if op==52 and q[-2:]==[0x4001,bits(.1)]:
                # At N=V=L EDF6 dielectric GGX peak = .04/(4*r^4).
                # Bound it by EDF4.1's unit Phong peak. Approximation for
                # oblique views/metal; never sharpen already rough pixels.
                q[-1]=bits((.04/4)**.25)
                edits.append('peak')
        require(len(q)==l,name)
        a[p:p+l]=q
        p+=l
    expected=[] if noenv else (['base mip','untinted cube'] if forward else
                               ['peak'] if field else ['peak','base RGB'])
    if name=='WATER_TRANSPARENT': expected.append('no extra environment')
    if name=='BUILD_WINDOW':expected.append('window reflectance')
    require(sorted(edits)==sorted(expected),(name,edits,expected))
    out=bytearray(b)
    struct.pack_into('<%dI'%len(a),out,off,*a)
    out[4:20]=dx.dxbc_checksum(out)
    validate(bytes(out))
    return bytes(out),edits

def compile_family(name,raw):
    doc=sgo.read(raw)[1]
    result=raw
    seen={}
    for k,entries in doc.items():
        if not k.startswith(('Deferred','Forward')):continue
        for e in entries:
            b=e[4]
            if b in seen:continue
            updated,edits=shader(name.removeprefix('SND_MAP_'),b)
            seen[b]=updated
            require(b in result,name)
            result=result.replace(b,updated)
            require(len(result)==len(raw),name)
    require(seen,name)
    check=sgo.read(result)[1]
    for k,entries in doc.items():
        if k.startswith(('Deferred','Forward')):
            for e in entries:e[4]=seen[e[4]]
    require(doc==check,name)
    return dict(stock=digest(raw),out=digest(result),passes=len(seen),rules=edits,
                changes=[[i,t] for i,t in enumerate(result) if raw[i]!=t])

if __name__=='__main__':
    source=rootcpk.Game(edf41src.find(),'DX11.cpk')
    target=rootcpk.Game(sys.argv[1],'DX11.cpk')
    recipes={}
    for folder,file in source.cpk.index:
        if not (file.startswith('SND_MAP_') or file=='TEST_WAVE.SGO'):continue
        name=file[:-4]
        r=compile_family(name,target.read(folder,file))
        r['source']=digest(source.read(folder,file))
        recipes[name]=r
        print(name,r['rules'],r['passes'])
    Path(sys.argv[2]).write_text(json.dumps(recipes,sort_keys=True,indent=1))


