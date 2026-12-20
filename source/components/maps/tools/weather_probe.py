"""Measure angular filters from native DDS levels and build a single-probe weather RAB.

Keep MDB materials untouched. A fitted kernel approximates the observed mip response,
not the unpublished offline filter. Only the original probe supplies output pixels.
"""
from pathlib import Path
import sys,struct,json
import numpy as np
# Optional local wheels for this workspace. Prefer installed packages.
sys.path.append(str(Path(__file__).resolve().parents[4]/'deps/render41'))
import texture2ddecoder as td
import ispc_texcomp as it
here=Path(__file__).resolve().parent
for part in ('maps','objects','missions','audio'):
    sys.path.insert(0,str(here.parents[1]/part/'pylib'))
import mdb,dsgo,bigmap,rootcpk,edf41src
import source_weather_mae_b02 as weather

SIZES=(512,256,128,64,32,16,8,4)
LOW=(32,16,8,4,2,1)
# Annuli in degrees around the reflection direction.
EDGES=(0,.35,.7,1.4,2.8,5.6,11.2,22.4,44.8,70,90)

def require(cond,why):
    if not cond: raise ValueError(why)

def directions(n,idx):
    face,y,x=idx//(n*n),idx//n%n,idx%n
    u,v=(x+.5)*2/n-1,(y+.5)*2/n-1
    o=np.ones_like(u)
    d=np.stack([np.choose(face,a) for a in ((o,-o,u,u,u,-u),(-v,-v,o,-o,-v,-v),(-u,u,v,-v,o,-o))],-1)
    return (d/np.linalg.norm(d,axis=-1,keepdims=True)).astype('f')

def sample(a,d):
    x,y,z=d.T
    axis=np.abs(d).argmax(1)
    q=np.choose(axis,(x,y,z))
    f=axis*2+(q<0)
    n=a.shape[1]
    def at(t):return np.clip(((t/abs(q)+1)*(n/2)).astype(int),0,n-1)
    return a[f,at(np.choose(f,(-y,-y,z,-z,-y,-y))),at(np.choose(f,(-z,z,x,x,x,-x)))]

def basis(a,d,count,last):
    # Equal solid angle samples within each annulus. Crossing face edges is intentional.
    u=np.cross(d,np.eye(3,dtype='f')[np.abs(d).argmin(1)])
    u/=np.linalg.norm(u,axis=1,keepdims=True)
    v=np.cross(d,u)
    yield sample(a,d)
    bounds=np.cos(np.deg2rad(EDGES))
    k=np.arange(count)+.5
    phi=k*2.39996323
    for i in range(last):
        c=bounds[i]+(bounds[i+1]-bounds[i])*k/count
        r=np.sqrt(1-c*c)
        rays=np.stack((c,r*np.cos(phi),r*np.sin(phi))).astype('f')
        pts=(np.stack((d,u,v),axis=-1)@rays).transpose(0,2,1)
        yield sample(a,pts.reshape(-1,3)).reshape(len(d),count,3).mean(1)

def native(data,sizes,probe):
    stride=sum(max(4,n)**2 for n in sizes)
    j=148+6*probe*stride
    require(struct.unpack_from('<4I',data,128)==(95,3,4,(len(data)-148)//(6*stride)) and
            struct.unpack_from('<I',data,28)[0]==len(sizes),'unexpected native profile')
    result=[]
    for n in sizes:
        step=max(4,n)**2
        faces=[]
        for face in range(6):
            offset=j+face*stride
            raw=td.decode_bc6(data[offset:offset+step],max(n,4),max(n,4))
            faces.append(np.frombuffer(raw,np.uint8).reshape(max(n,4),max(n,4),4)[:n,:n,2::-1])
        j+=step
        result.append(np.array(faces,dtype='f')/255)
    return result

def calibrate(game,path):
    from scipy.optimize import nnls
    g=rootcpk.Game(str(game),'Chunk02.cpk')
    samples={}; rng=np.random.default_rng(515)
    for name in ('NW_DANTI01','IG_2000MCITY','NW_DANTI601'):
        rab=mdb.rab_read(g.read('MAP',name+'_EVENING.RAB'))
        files={'.lod.' in f.name.lower():f.data for f in rab.files if 'localenv' in f.name.lower()}
        for p in (0,1):
            hd=native(files[False],SIZES,p)
            for label,chain in [('hd',hd),('lod',native(files[True],LOW,p))]:
                for level,y in enumerate(chain):
                    if label=='hd' and level==0:continue
                    n=y.shape[1]
                    idx=rng.choice(6*n*n,min(480,6*n*n),replace=False)
                    x=np.stack(list(basis(hd[0],directions(n,idx),128,len(EDGES)-1)),axis=-1)
                    samples.setdefault((label,n),[]).append((x.reshape(-1,x.shape[-1]),y.reshape(-1,3)[idx].ravel()))
    profile={'edges':EDGES,'hd':{},'lod':{}}
    for (label,n),pairs in samples.items():
        def join(part):return [np.concatenate(t) for t in zip(*part)]
        x,y=join(pairs[:4]); test,ref=join(pairs[4:])
        weights=nnls(np.vstack([x,np.full(x.shape[1],100)]),np.r_[y,100])[0]
        weights[weights<.002]=0
        weights/=weights.sum()
        mae=np.mean(abs(test@weights-ref))
        print(label,n,round(mae,5),round(float(np.mean(abs(test[:,0]-ref))),5),weights.round(3))
        profile[label][n]=weights.tolist()
    path.write_text(json.dumps(profile,indent=2))

def encode(images):
    n=images[0].shape[1]
    hdr=bytearray(148)
    struct.pack_into('<4s7I',hdr,0,b'DDS ',124,0xa1007,n,n,n*n,1,len(images))
    struct.pack_into('<II4s',hdr,76,32,4,b'DX10')
    struct.pack_into('<II',hdr,108,0x401008,0xfe00)
    struct.pack_into('<5I',hdr,128,95,3,4,1,0)
    enc=it.BC6HEncSettings.from_profile('fast')
    for f in range(6):
        for level,a in enumerate(images):
            size=n>>level
            block=max(4,size)
            rgba=np.ones((block,block,4),np.float16)
            rgba[:,:,:3]=np.pad(a[f],((0,block-size),(0,block-size),(0,0)),mode='edge')
            data=it.compress_blocks_bc6h(it.RGBASurface(rgba.tobytes(),block,block,8*block),enc)
            require(len(data)==block*block,'BC6H size')
            check=np.frombuffer(td.decode_bc6(data,block,block),np.uint8).reshape(block,block,4)[:size,:size,2::-1]/255.
            require(np.mean(abs(check-a[f]))<.035,'BC6H error')
            hdr.extend(data)
    return bytes(hdr)


def filtered(a,n,weights):
    w=np.array(weights,dtype='f')
    require(len(w)==len(EDGES) and np.all(w>=0) and abs(w.sum()-1)<1e-5,'invalid profile')
    last=np.flatnonzero(w)[-1]
    result=np.zeros((6*n*n,3),dtype='f')
    count=min(2048,max(32,8192//n))
    for start in range(0,len(result),max(64,65536//count)):
        end=min(start+max(64,65536//count),len(result))
        d=directions(n,np.arange(start,end))
        for weight,layer in zip(w,basis(a,d,count,last)):
            result[start:end]+=weight*layer
    return result.reshape(6,n,n,3)

def replace_probe(item,hd):
    require(item.folder==0 and item.flag==0 and item.stored.startswith(b'CMPL'),
            'expected a CMPL entry in the base texture folder')
    item.stored=mdb.cmpl_compress(hd)
    require(item.stored.startswith(b'CMPL') and item.data==hd,'CMPL verification failed')

def convert(original,mae,preset,profile):
    require(tuple(profile['edges'])==EDGES,'angular grid mismatch')
    (area,rmpa),(_,data)=bigmap.Marc.parse(mae).files
    meta=weather.verify_source_mae(mae,area,weather.sha(rmpa),weather=preset)
    require(meta['spawn_count']==1,'requires one source probe')
    doc=dsgo.parse(data)
    scene=dsgo.to_py(dsgo.parse(doc.root.get(preset).data).root)
    ref,name=scene['_envMap']
    require(ref.lower()==area.lower() and name.lower().endswith('.dds'),'bad MAE reference')
    archive=mdb.rab_read(original)
    require(archive.folders==['TEXTURE'],'expected original EDF4.1 weather archive')
    item,=[f for f in archive.files if f.name.lower()==name.lower()]
    tex=item.data
    require(tex[:4]==b'DDS ' and tex[84:88]==b'DXT1' and len(tex)==128+6*1024*512
            and struct.unpack_from('<II',tex,12)==(1024,1024)
            and struct.unpack_from('<I',tex,28)[0]<=1 and struct.unpack_from('<I',tex,112)[0]==0xfe00,
            'unsupported source probe')
    raw=td.decode_bc1(tex[128:],1024,6144)
    rgb=np.frombuffer(raw,np.uint8).reshape(6,1024,1024,4)[:,:,:,2::-1].astype('f')/255
    a=rgb.reshape(6,512,2,512,2,3).mean((2,4))
    # EDF+1630BC looks up the literal MAE name as env_dds. Preserve its
    # ordinary TEXTURE binding even when HD assets are not resident.
    chain=[a if n==512 else filtered(a,n,profile['hd'][str(n)]) for n in SIZES]
    hd=encode(chain)
    decoded=native(hd,SIZES,0)
    errors=[float(np.mean(abs(x-y))) for x,y in zip(chain,decoded)]
    require(max(errors)<.035,'round trip mismatch')
    print('hd max level MAE',max(errors))
    replace_probe(item,hd)
    result=mdb.rab_write(archive)
    require(mdb.rab_read(result)==archive,'RAB round trip mismatch')
    return result

def build(mae_file,preset,dest):
    require(mae_file.stem.lower().endswith('_'+preset.lower()),'preset mismatch')
    src=rootcpk.Game(edf41src.find(),'Chunk01.cpk')
    original=src.read('MAP',mae_file.stem+'.RAB')
    profile=json.loads((here/'weather_probe_profile.json').read_text())
    out=convert(original,mae_file.read_bytes(),preset.lower(),profile)
    dest.mkdir(exist_ok=True,parents=True)
    file=dest/(mae_file.stem+'.RAB')
    with file.open('xb') as f:f.write(out)
    print(file,weather.sha(out))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    fit=commands.add_parser('calibrate')
    fit.add_argument('game',type=Path)
    fit.add_argument('profile',type=Path)
    stage=commands.add_parser('build')
    stage.add_argument('mae',type=Path)
    stage.add_argument('preset')
    stage.add_argument('dest',type=Path)
    args=parser.parse_args()
    if args.command=='calibrate':
        calibrate(args.game,args.profile)
    else:
        build(args.mae,args.preset,args.dest)

