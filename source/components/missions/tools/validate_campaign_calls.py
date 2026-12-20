from pathlib import Path
import sys,re,json,hashlib,collections
P,G,R,O=map(Path,sys.argv[1:])
sys.path[:0]=[str(P/'source/components/missions'/x) for x in ('tools','pylib')]
from build_raw_edf41_missions import ArchiveSet
def clean(s):
    return re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',lambda m:'""' if m[0][0]=='"' else ' ',s,flags=re.S)
def sig(s):
    found=set()
    for m in re.finditer(r'\b(\w+)\s*\(([^()]*)\)\s*(?:const\s*)?(?=\{|;|$)',s):
        name,args=m.groups()
        if name in ('if','for','while','switch'):continue
        n=0 if not args.strip() else 1+args.count(',')
        for k in range(n-args.count('='),n+1):found.add((name,k))
    return found
def scan(s):
    stack=[]
    for m in re.finditer(r'\w+|[(){},\[\]]|[^\s]',s):
        v=m[0]
        if v in ('(','[','{'):
            stack.append([v,m.end(),0])
        elif v==',' and stack:stack[-1][2]+=1
        elif v in (')',']','}'):
            op,start,n=stack.pop()
            if op+v not in ('()','[]','{}'):raise ValueError(start)
            if op!='(':continue
            hit=re.search(r'(\w+)\s*$',s[max(0,start-132):start-1])
            if not hit or hit[1] in ('if','for','while','switch','return','cast'):continue
            if re.match(r'\s*\{',s[m.end():m.end()+80]):continue
            yield hit[1],(n+1 if s[start:m.start()].strip() else 0)
    if stack:raise ValueError('open bracket')
def main():
    dll=(G/'EDF.dll').read_bytes()
    common=clean(ArchiveSet(G).read('MISSION/ASCOMMON.H').decode('utf8'))
    native=set()
    for v in re.findall(rb'[ -~]{4,}',dll):
        if re.fullmatch(rb'[\w:&@<> ]+ \w+\([^()]*\)(?: const)?',v):native.update(sig(v.decode('ascii')))
    decl=re.search(r'kDeclaration\[\]="([^"]+)"',(P/'source/components/compatibility/src/edf41missioncmd.cpp').read_text(encoding='utf8'))[1]
    compat=sig(decl)
    report=json.loads((R.parents[2]/'BUILD_REPORT.json').read_bytes())
    if hashlib.sha256(dll).hexdigest()!=report['target_edf_dll_sha256']:raise ValueError('Wrong DLL')
    header=set()
    for m in re.finditer(r'\b(\w+)\s*\(([^()]*)\)\s*\{',common):header.update(sig(m[0]))
    plugin=(R/'plugins/EDF41Compatibility.dll').read_bytes()
    if hashlib.sha256(plugin).hexdigest()!=report['files_sha256']['plugins/EDF41Compatibility.dll'] or decl.encode() not in plugin:raise ValueError('Missing compatibility declaration')
    errors=collections.Counter()
    counts=collections.Counter()
    examples={}
    missions={}
    for path in sorted(R.glob('*/missions/*/MISSION.AC')):
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=report['files_sha256'][path.relative_to(R).as_posix()]:raise ValueError(path)
        raw=data.decode('utf-8-sig')
        if re.findall(r'#include\s+"([^"]+)"',raw)!=['app:/Mission/AsCommon.h']:raise ValueError(path)
        s=clean(raw)
        local=set()
        for m in re.finditer(r'\b(\w+)\s*\(([^()]*)\)\s*\{',s):
            local.update(sig(m[0]))
        code=re.sub(r'//[^\n]*|/\*.*?\*/',' ',raw,flags=re.S)
        threads=re.findall(r'\binternal_CreateThread\(\s*"([^"]+)"',code)
        init=re.findall(r'\binternal_InitEventThread\(\s*\d+,[^,]*,\s*"([^"]+)"',code)
        voids=collections.Counter(re.findall(r'\bvoid\s+(\w+)\s*\(\s*\)\s*\{',s))
        for target in ['Main',*threads,*init]:
            if voids[target]!=1:raise ValueError((path,target,voids[target]))
        names=collections.Counter(scan(s))
        if names['internal_CreateThread',1]!=len(threads) or names['internal_InitEventThread',4]!=len(init):raise ValueError((path,'dynamic targets'))
        missions[path.relative_to(R).as_posix()]=dict(calls=sum(names.values()),created=len(threads),initialized=len(init))
        for key,n in names.items():
            for kind,db in [('cast',{('int',1)}),('local',local),('header',header),('dll',native),('compat',compat)]:
                if key in db:counts[kind]+=n;break
            else:
                token='%s/%d'%key
                errors[token]+=n
                examples.setdefault(token,path.parent.name)
    print(len(missions),counts,len(errors),errors.most_common(35))
    if errors or len(missions)!=147:raise ValueError(examples)
    result=dict(scope='Static call names, arities and literal event bindings only. No compiler or gameplay.',counts=counts,missions=missions,created=sum(r['created'] for r in missions.values()),initialized=sum(r['initialized'] for r in missions.values()))
    print(result['created'],result['initialized'])
    with O.open('x') as out:json.dump(result,out,indent=2)
main()

