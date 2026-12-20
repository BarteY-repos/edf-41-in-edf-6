"""Publish RC1.4 from the fixed RC1.3 baseline. Unchanged payloads are immutable hard links."""
from pathlib import Path
import sys,json,hashlib,os,struct
from map_members_rc14 import normalize,validate_routes
from bigmap import Marc
def sha(f):
    with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
def require(ok,detail):
    if not ok:raise ValueError(detail)
def reproduce(data):
    b=Marc.parse(data).get('map.rmpa')
    n,offset=struct.unpack_from('>2I',b,0x3c)
    # EDF6 swaps each previous route's index array in place. The malformed
    # first array aliases the next two records, including the SGO float.
    b=bytearray(b)
    pos=0x30+offset
    for expected in [(59,0),(1,44)]:
        cnt,off=struct.unpack_from('>2I',b,pos+12)
        require((cnt,off)==expected,'M190 preceding routes')
        for j in range(pos+off,pos+off+4*cnt,4):b[j:j+4]=b[j:j+4][::-1]
        pos+=24
    count,idx=struct.unpack_from('>2I',b,pos+12)
    start=0x1d0de6b1d0c+idx
    fault=0x1d0de893000
    require((n,offset,pos,count,idx)==(0x16c50,0x1b9c,0x1bfc,0xbf800000,8),'M190 signature')
    require(pos+idx+4*count>len(b) and count-(fault-start)//4==0xbf787b45,'R8 mismatch')
    return dict(route_count=n,table_offset=offset,third_record=pos,invalid_count=count,remaining=hex(count-(fault-start)//4))
def publish(old,dest):
    report=old/'BUILD_REPORT.json'
    require(sha(report)=='163be3bf00cc32819abe08df75dfbe9c8d1256b7af83331a4c2b159beadde346','wrong baseline')
    d=json.loads(report.read_bytes())
    root=old/d['bundle']
    hashes=d['files_sha256']
    stats={}
    changed={}
    missions=0
    for rel,h in hashes.items():
        f=root/rel
        require(f.resolve().is_relative_to(root.resolve()) and sha(f)==h,rel)
        if rel.endswith('.MAC'):
            data=f.read_bytes()
            new,stats[f.stem]=normalize(data)
            if f.stem=='NW_KOUSOUBLD01':proof=reproduce(data)
            require(normalize(new)[0]==new,rel)
            if new!=data:changed[rel]=new
        if rel.endswith('.RMPA'):
            validate_routes(f.read_bytes())
            missions+=1
    require((len(stats),len(changed),missions)==(16,9,151),'coverage')
    meta=json.loads((root/'bundle.json').read_bytes())
    meta['version']='0.5.0-active-rc1.4'
    changed['bundle.json']=(json.dumps(meta,indent=2,ensure_ascii=False)+'\n').encode()
    d['map_member_hotfix']=dict(maps=stats,rc13_repro=proof,mission_routes=missions,changed=sorted(changed),prior=sha(report))
    temp=dest.with_name('.'+dest.name+'.stage')
    if dest.exists():raise FileExistsError(dest)
    temp.mkdir()
    for rel in hashes:
        f=temp/d['bundle']/rel
        f.parent.mkdir(parents=True,exist_ok=True)
        if rel in changed:
            f.write_bytes(changed[rel])
            hashes[rel]=hashlib.sha256(changed[rel]).hexdigest()
            require(sha(f)==hashes[rel],rel)
        else:os.link(root/rel,f)
    (temp/'BUILD_REPORT.json').write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf8')
    readme=(old/'CZYTAJ.md').read_text(encoding='utf8').replace('Active RC1.3','Active RC1.4')
    lines=readme.splitlines()
    lines[2]='RC1.4 poprawia format tras na 9 mapach IG i NW oraz reguły drzew. Przy wyłączonej grze zainstaluj cały pakiet z tej wersji. Nie mieszaj plików MAC z wcześniejszym wydaniem.'
    (temp/'CZYTAJ.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    temp.rename(dest)
    print(sha(dest/'BUILD_REPORT.json'),proof)
if __name__=='__main__':publish(*map(Path,sys.argv[1:]))
