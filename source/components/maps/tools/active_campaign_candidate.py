"""Source-gated release candidate. Never writes to a game installation."""
from pathlib import Path
import sys,json,hashlib,shutil
from map_members_rc14 import normalize,validate_routes
from ordered_nav_binding import read
from prepare_ordered_profile import prepare,serialize_verified
from build_raw_edf41_missions import ArchiveSet

def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def save(f,data):
    with f.open('x',encoding='utf8') as stream:json.dump(data,stream,ensure_ascii=False,indent=2)
def split_key(name):
    level,profile=name.rsplit('_',1)
    return level+{'HUMAN':'.NAVMESH_H','BIG':'.NAVMESH'}[profile]

def inspect(p,w,b,verify=False):
    base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
    original=b/'BUILD_REPORT.json'
    if digest(original)!=read(base/'NAV_CONVERTED_HEIGHTS.json')['bundle_report_sha256']:raise ValueError('Different collision baseline')
    report=read(original)
    root=b/report['bundle']
    files=report['files_sha256']
    packs=read(root/'bundle.json')
    if (report['counts']!={'campaign':98,'dlc1':26,'dlc2':23} or report['map_donors'] or report['all_forces_runtime_dependency'] or
        packs['dependencies'] or [(v['id'],v['preferred_slot']) for v in packs['packs']]!=[('campaign',7),('dlc1',10),('dlc2',11)]):
        raise ValueError('Campaign definition')
    actual={f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file()}
    if actual!=set(files):raise ValueError(('Inventory change',len(actual-set(files)),len(set(files)-actual)))
    if verify:
        for rel,h in files.items():
            f=root/rel
            if not f.resolve().is_relative_to(root.resolve()) or digest(f)!=h:raise ValueError(rel)
    inputs=read(base/'NAV_ORDERED_PROFILES.json')['profiles']
    bindings=read(base/'NAV_BINDING_DRY.json')['profiles']
    levels=read(base/'NAV_SOURCE_SLOT_LAYOUT.json')['maps']
    if len(levels)!=16 or set(inputs)!={l+'_'+v for l in levels for v in ['HUMAN','BIG']} or inputs.keys()!=bindings.keys():raise ValueError('Coverage')
    progress=read(base/'CAMPAIGN_SUCCESSOR_LISTS.json')
    replacements={}
    for rel,rec in progress.items():
        pack,_,item=rel.split('/')
        staged=w/'lists24'/(pack+'_'+item)
        if files[rel]!=rec['input_sha256'] or digest(staged)!=rec['output_sha256'] or rec['terminal']!=report['counts'][pack]:raise ValueError(rel)
        replacements[rel]=staged
    if len(replacements)!=6:raise ValueError('Progress')
    completed={}
    for name,src in inputs.items():
        if digest(w/'ordered22'/(name+'.npz'))!=src['ordered_sha256']:raise ValueError(name)
        for ext in ('.HKT','.NVMD'):
            if 'override/MAP/'+split_key(name)+ext not in files:raise ValueError(name)
        path=w/'pre25'/(name+'.json')
        if not path.exists():continue
        row=read(path)
        if (row['profile']!=name or row['files_generated'] is not False or row['ordered_sha256']!=src['ordered_sha256'] or
            row['ordered_rows_sha256']!=bindings[name]['ordered_rows_sha256'] or
            any(row[k]!=bindings[name]['counts'][k] for k in ('a','b','c')) or
            any(row['counts'][k]!=src['verified_counts'][k] for k in ('faces','tiles','seams','links')) or row['counts']['clusters']<1):
            raise ValueError('Mismatch '+name)
        completed[name]=row
    print('Prepared',len(completed),'of',len(inputs),'missing',sorted(inputs.keys()-completed.keys()),flush=True)
    return root,report,packs,replacements,completed

def main():
    p,w,b,game=map(Path,sys.argv[1:5])
    mode=sys.argv[5]
    if mode not in ('status','check','serialize','assemble'):raise ValueError(mode)
    root,report,packs,repl,approved=inspect(p,w,b,mode=='check')
    if mode in ('check','status'):return
    if len(approved)!=32:raise ValueError('Incomplete ordered profiles')
    ready=read(w/'ready26.json')['profiles']
    if ready.keys()!=approved.keys():raise ValueError('Incomplete tile evidence')
    for key,proof in approved.items():
        if any(ready[key][k]!=v for k,v in proof.items()):raise ValueError('Changed proof '+key)
        graph=read(w/'graph21'/(key+'.json'))
        fingerprint=hashlib.sha256()
        import gzip
        for uid,n,sha in graph['order']:
            with gzip.open(w/'tile25'/(sha+'.json.gz'),'rb') as stream:fingerprint.update(stream.read(32))
        if fingerprint.hexdigest()!=ready[key]['wire_input_sha256']:raise ValueError('Changed tile cache '+key)
    stage=p/'active_nav_candidate_2026_12_13'
    if mode=='serialize':
        stage.mkdir(exist_ok=True)
        import os
        if Path(os.environ['EDF_TILE_CACHE']).resolve()!=(w/'tile25').resolve():raise ValueError('Expected verified tile cache')
        arch=ArchiveSet(game)
        selected=sys.argv[6:] or sorted(approved,key=lambda k:approved[k]['counts']['faces'])
        if set(selected)-approved.keys() or len(selected)!=len(set(selected)):raise ValueError('Bad profile subset')
        for name in selected:
            path=stage/(name+'.json')
            if path.exists():continue
            topology,plan,proof=prepare(p,arch,w/'ordered22',name,6)
            hkt,nvmd,result=serialize_verified(topology,plan,proof,approved)
            inv=result['cross_file_invariants']
            if not inv['active_source'] or not inv['face_data_all_valid'] or inv['face_data_entries_checked']!=proof['counts']['faces']:raise ValueError(name)
            hashes={}
            for ext,raw in [('.HKT',hkt),('.NVMD',nvmd)]:
                file=stage/(split_key(name)+ext)
                hashes[file.name]=hashlib.sha256(raw).hexdigest()
                if not file.exists():
                    with file.open('xb') as stream:stream.write(raw)
                if digest(file)!=hashes[file.name]:raise ValueError(file)
            save(path,dict(proof=proof,hashes=hashes,invariants=inv))
            print(name,len(hkt),len(nvmd),flush=True)
            del topology,plan,hkt,nvmd,raw
        return
    decoded=read(w/'pairs26.json')['profiles']
    if decoded.keys()!=approved.keys() or digest(root/'bundle.json')!=report['files_sha256']['bundle.json']:raise ValueError('Missing disk verification')
    for name,proof in approved.items():
        pair=read(stage/(name+'.json'))
        replay=read(w/'replay27'/(name+'.json'))
        if (replay['input_sha256']!=digest(stage/(name+'.json')) or replay['dll']!=report['target_edf_dll_sha256'] or
            replay['result']['faces']!=proof['counts']['faces'] or decoded[name]['hashes']!=pair['hashes']):raise ValueError('Unverified pair '+name)
        if pair['proof']!=proof or not pair['invariants']['active_source']:raise ValueError(name)
        for ext in ('.HKT','.NVMD'):
            file=stage/(split_key(name)+ext)
            if digest(file)!=pair['hashes'][file.name]:raise ValueError(file)
            repl['override/MAP/'+file.name]=file
    if len(repl)!=70:raise ValueError('Partial replacement')
    target=p/'EDF41_Standalone_MissionBundle_2026-12-13_Active_RC1'
    if target.exists():raise FileExistsError(target)
    temp=p/'.EDF41_Active_RC1_staging'
    temp.mkdir()
    dest=temp/report['bundle']
    hashes={}
    for rel,old in report['files_sha256'].items():
        f=dest/rel
        f.parent.mkdir(parents=True,exist_ok=True)
        if rel=='bundle.json':
            packs['version']='0.5.0-active-rc1'
            save(f,packs)
        else:
            src=repl.get(rel,root/rel)
            if not src.resolve().is_relative_to((p if rel not in repl else src.parent).resolve()):raise ValueError(rel)
            if rel.endswith('.MAC'):
                if digest(src)!=old:raise ValueError(rel)
                converted,_=normalize(src.read_bytes())
                f.write_bytes(converted)
                expected=hashlib.sha256(converted).hexdigest()
            else:
                if rel.endswith('.RMPA'):validate_routes(src.read_bytes())
                shutil.copyfile(src,f)
                expected=digest(src) if rel in repl else old
            if digest(f)!=expected:raise ValueError(rel)
        hashes[rel]=digest(f) if rel=='bundle.json' else expected
        if len(hashes)%250==0:print('Copied and verified',len(hashes),flush=True)
    report['files_sha256']=hashes
    report['sk_full_resolution_ground'].pop('static_nav_readback',None)
    report.update(active_nav_preflight=approved,active_nav_structural_readback=True,active_nvmd_qualified=False,runtime_tested=False)
    save(temp/'BUILD_REPORT.json',report)
    (temp/'CZYTAJ.md').write_text("""# EDF4.1 Standalone — kandydat do testów offline

Wymaga EDF6 i zgodnej Mod Platform z obsługą legacy_import. Użyj jednej wersji EDF41_Standalone w Mods/MissionBundles. Nie łącz ze starszym pakietem o tym samym identyfikatorze. Własny moduł EDF41Compatibility.dll wchodzi w skład pakietu. All Forces nie jest wymagane.

W menu offline sprawdź kampanię 98 misji, DLC 1 z 26 misjami i DLC 2 z 23 misjami. Zacznij od misji 1 Reconvene (M190) i sprawdź odblokowanie drugiej. DLC 1 zaczyna się od Air Offensive (M710), a DLC 2 od Tracking Bogeys (M709).

W misji 43 Crossing (M501) sprawdź przejście mostem przed zniszczeniem i suchą trasę pod nim w obu stanach. Po zniszczeniu górą nie powinno być ciągłego przejścia.

Jeżeli korzystasz z sondy WinDbg opisanej w handoffie, dla MAPB 311 w obu światach oczekiwany jest ten sam indeks B przed i po zniszczeniu. W tej wersji A[311] ma wartość 312 (0x0138). Oczekiwana zmiana maski wynosi 1 → 0. Zanotuj też, czy NPC przy próbie przejścia zawraca, obchodzi przeszkodę czy spada.

Pakiet ma aktywną nawigację HUMAN i BIG dla 16 map. Testy statyczne nie potwierdzają kompilacji skryptów w grze, zachowania AI, kontaktu z terenem ani ukończenia kampanii. Tryb sieciowy nie został sprawdzony.
""",encoding='utf8')
    temp.rename(target)
    print(target)

if __name__=='__main__':main()
