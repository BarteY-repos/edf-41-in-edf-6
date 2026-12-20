"""Build one BC6H environment probe from the original HillyCity evening cube."""
from pathlib import Path
import sys,struct
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'components/maps/pylib'))
import mdb
import numpy as np
from scipy.ndimage import gaussian_filter
import texture2ddecoder as td
import ispc_texcomp as it

def half(a):
    n=a.shape[1]//2
    return a.reshape(6,n,2,n,2,3).mean(axis=(2,4))

def blur(a,sigma):
    # Extend faces across edges using the Direct3D cube direction convention.
    n=a.shape[1]
    pad=int(np.ceil(3*sigma))
    grid=(np.arange(-pad,n+pad,dtype=np.float32)+.5)*(2/n)-1
    u,v=np.meshgrid(grid,grid)
    one=np.ones_like(u)
    out=[]
    for x,y,z in [(one,-v,-u),(-one,-v,u),(u,one,v),(u,-one,-v),(u,-v,one),(-u,-v,-one)]:
        axis=np.argmax(np.abs([x,y,z]),axis=0)
        q=np.maximum(np.maximum(abs(x),abs(y)),abs(z))
        face=axis*2+(np.choose(axis,[x,y,z])<0)
        i=np.choose(face,[-z,z,x,x,x,-x])/q
        j=np.choose(face,[-y,-y,z,-z,-y,-y])/q
        def at(t):return np.clip(((t+1)*(n/2)).astype(int),0,n-1)
        tile=a[face,at(j),at(i)]
        out.append(gaussian_filter(tile,(sigma,sigma,0),truncate=3)[pad:pad+n,pad:pad+n])
    return np.stack(out)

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
            assert len(data)==block*block
            check=np.frombuffer(td.decode_bc6(data,block,block),np.uint8).reshape(block,block,4)[:size,:size,2::-1]/255.
            assert np.mean(abs(check-a[f]))<.035
            hdr.extend(data)
    return bytes(hdr)

def build(source,dest):
    archive=mdb.rab_read(source.read_bytes())
    assert archive.folders==['TEXTURE']
    item,=[f for f in archive.files if f.name.lower()=='ig_env_hc_evening.dds']
    tex=item.data
    assert tex[84:88]==b'DXT1' and len(tex)==128+6*1024*512 and struct.unpack_from('<I',tex,112)[0]==0xfe00
    raw=td.decode_bc1(tex[128:],1024,6144)
    a=half(np.frombuffer(raw,np.uint8).reshape(6,1024,1024,4)[:,:,:,2::-1].astype(np.float32)/255.)
    chain=[a]
    for sigma in (4.,5.,5.,4.,3.,1.8,1.1):
        a=half(a)
        chain.append(blur(a,sigma))
    low=chain[4:]+[half(chain[-1]),half(half(chain[-1]))]
    hd=encode(chain)
    lod=encode(low)
    assert len(hd)==2097268 and len(lod)==8500
    print('BC6H levels',[(x.shape[1],round(float(x.mean()),4),round(float(x.std()),4)) for x in chain])
    name=item.name
    item.name=name[:-4]+'.lod.dds'
    item.stored=lod
    archive.folders.append('HD-TEXTURE')
    archive.files.append(mdb.RabFile(name,1,1,hd))
    result=mdb.rab_write(archive)
    assert mdb.rab_read(result)==archive
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(result)
if __name__=='__main__':build(Path(sys.argv[1]),Path(sys.argv[2]))

