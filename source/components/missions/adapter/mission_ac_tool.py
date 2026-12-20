#!/usr/bin/env python3
"""Canonical EDF5 ASM -> EDF6 AngelScript/.AC source workflow.

This consolidates the maintained ``convert_asm_to_angelscript.py`` +
``edf6_fixups.py`` lineage and replaces hard-coded batch wrappers.  It does NOT
copy EDF5 RMPA files as part of mission conversion: RMPA has its own
CONVERT_REQUIRED contract and must go through ``rmpa_tool.py`` with explicit
per-map parameters.

The output `.AC` is EDF6 AngelScript source text (UTF-8 BOM), not proof that the
game compiler/runtime accepts the mission. Offline validation, loader/runtime
results and native behavioral parity remain separate evidence levels.
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path
_HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(_HERE))
import mission_ac_engine as transpiler


def sha(p:Path): return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def validate_ac(path:Path):
    raw=path.read_bytes(); errors=[]; warnings=[]
    if not raw.startswith(b'\xef\xbb\xbf'): warnings.append('UTF-8 BOM absent (allowed; BOM is a convention, not a runtime gate)')
    try: text=raw.decode('utf-8-sig')
    except UnicodeDecodeError as e: text=''; errors.append(f'invalid UTF-8: {e}')
    if text.count('{')!=text.count('}'): errors.append('unbalanced braces (coarse structural check)')
    if re.search(r'(?i)[a-z]:\\|file:///',text): errors.append('contains host-local filesystem reference')
    # app:/ is an EDF engine resource namespace and is valid; historical
    # ac_validate.py incorrectly treated every app:/ occurrence as non-portable.
    pending=len(re.findall(r'(?i)pending confirmation|UNHANDLED OPCODE|UNHANDLED CONTROL FLOW|UNRESOLVED',text))
    if pending: warnings.append(f'{pending} unresolved/pending conversion marker(s)')
    return {'path':str(path),'sha256':sha(path),'bytes':len(raw),'errors':errors,'warnings':warnings,'offline_structural_pass':not errors}


def cmd_transpile(a):
    src,out=Path(a.input),Path(a.output); report=Path(a.report) if a.report else None
    out.parent.mkdir(parents=True,exist_ok=True)
    if report: report.parent.mkdir(parents=True,exist_ok=True)
    transpiler.transpile(str(src),str(out),str(report) if report else None)
    v=validate_ac(out)
    print(json.dumps({'source':str(src),'source_sha256':sha(src),'output':v,'evidence_level':'offline only'},indent=2,ensure_ascii=False))
    if v['errors']: raise SystemExit(1)


def cmd_validate(a):
    v=validate_ac(Path(a.input)); print(json.dumps(v,indent=2,ensure_ascii=False)); raise SystemExit(0 if not v['errors'] else 1)


def _report_diagnostic_severities(path:Path):
    result={'info':0,'warning':0,'error':0}
    if not path.exists():
        return result
    text=path.read_text(encoding='utf-8',errors='replace')
    m=re.search(r'Diagnostic severities:\s*info=(\d+),\s*warning=(\d+),\s*error=(\d+)',text)
    if m:
        result={k:int(v) for k,v in zip(('info','warning','error'),m.groups())}
    return result


def cmd_batch(a):
    root=Path(a.asm_root); outroot=Path(a.out_root); rows=[]
    files=sorted(root.rglob(a.pattern))
    for src in files:
        rel=src.parent.relative_to(root); out=outroot/rel/'MISSION.AC'; rep=outroot/rel/'MISSION.transpile-report.txt'
        out.parent.mkdir(parents=True,exist_ok=True)
        row={'source':str(src),'output':str(out),'ok':False}
        try:
            transpiler.transpile(str(src),str(out),str(rep))
            row['validation']=validate_ac(out)
            row['engine_diagnostics']=_report_diagnostic_severities(rep)
            row['ok']=(not row['validation']['errors'] and row['engine_diagnostics']['error']==0)
            if row['engine_diagnostics']['error']:
                row['error']=f"engine diagnostics contain {row['engine_diagnostics']['error']} error(s)"
        except Exception as e:
            row['error']=f'{type(e).__name__}: {e}'
        rows.append(row)
    summary={'inputs':len(rows),'offline_pass':sum(bool(x.get('ok')) for x in rows),'failed':sum(not bool(x.get('ok')) for x in rows),
             'engine_diagnostic_warnings':sum(x.get('engine_diagnostics',{}).get('warning',0) for x in rows),
             'engine_diagnostic_errors':sum(x.get('engine_diagnostics',{}).get('error',0) for x in rows),
             'rmpa_policy':'NOT COPIED. Convert MISSION.RMPA separately with tools/canonical/rmpa_tool.py.'}
    print(json.dumps({'summary':summary,'rows':rows},indent=2,ensure_ascii=False))
    if summary['failed']: raise SystemExit(1)



def cmd_show_lines(a):
    p=Path(a.input); lines=p.read_text(encoding=a.encoding,errors="replace").splitlines()
    start=max(1,a.start); end=min(len(lines),a.end)
    for i in range(start,end+1): print(f"{i}: {lines[i-1]}")


def cmd_grep(a):
    p=Path(a.input); lines=p.read_text(encoding=a.encoding,errors="replace").splitlines(); rx=re.compile(a.pattern,re.I if a.ignore_case else 0)
    hits=[]
    for i,line in enumerate(lines):
        if rx.search(line): hits.append(i)
    for i in hits[:a.limit]:
        lo=max(0,i-a.context); hi=min(len(lines),i+a.context+1)
        print(f"--- match line {i+1} ---")
        for j in range(lo,hi): print(f"{j+1}: {lines[j]}")
    print(json.dumps({"path":str(p),"matches":len(hits),"shown":min(len(hits),a.limit)},ensure_ascii=False))


def cmd_scan_tree(a):
    root=Path(a.root); rx=re.compile(a.pattern,re.I if a.ignore_case else 0); rows=[]
    for p in sorted(root.rglob(a.filename)):
        try:t=p.read_text(encoding=a.encoding,errors="replace")
        except Exception as e: rows.append({"path":str(p),"error":str(e)}); continue
        n=len(rx.findall(t))
        if n: rows.append({"path":str(p),"matches":n})
    print(json.dumps({"root":str(root),"pattern":a.pattern,"matching_files":len([x for x in rows if x.get('matches')]),"rows":rows},indent=2,ensure_ascii=False))


def cmd_remaining(a):
    root=Path(a.root); markers=[r"pending confirmation",r"UNHANDLED OPCODE",r"UNHANDLED CONTROL FLOW",r"UNRESOLVED",r"TODO(?:\b|:)" ]; rows=[]
    regs=[re.compile(x,re.I) for x in markers]
    for p in sorted(root.rglob(a.filename)):
        text=p.read_text(encoding=a.encoding,errors="replace")
        counts={rx.pattern:len(rx.findall(text)) for rx in regs}; total=sum(counts.values())
        if total: rows.append({"path":str(p),"total":total,"markers":counts})
    print(json.dumps({"root":str(root),"files_with_markers":len(rows),"total_markers":sum(x['total'] for x in rows),"rows":rows},indent=2,ensure_ascii=False))

def main():
    ap=argparse.ArgumentParser(description=__doc__); sp=ap.add_subparsers(dest='cmd',required=True)
    p=sp.add_parser('transpile');p.add_argument('input');p.add_argument('output');p.add_argument('--report');p.set_defaults(fn=cmd_transpile)
    p=sp.add_parser('validate');p.add_argument('input');p.set_defaults(fn=cmd_validate)
    p=sp.add_parser('batch');p.add_argument('asm_root');p.add_argument('out_root');p.add_argument('--pattern',default='MISSION.asm');p.set_defaults(fn=cmd_batch)
    p=sp.add_parser('show-lines');p.add_argument('input');p.add_argument('start',type=int);p.add_argument('end',type=int);p.add_argument('--encoding',default='utf-8-sig');p.set_defaults(fn=cmd_show_lines)
    p=sp.add_parser('grep');p.add_argument('input');p.add_argument('pattern');p.add_argument('--context',type=int,default=3);p.add_argument('--limit',type=int,default=50);p.add_argument('--ignore-case',action='store_true');p.add_argument('--encoding',default='utf-8-sig');p.set_defaults(fn=cmd_grep)
    p=sp.add_parser('scan-tree');p.add_argument('root');p.add_argument('pattern');p.add_argument('--filename',default='MISSION.AC');p.add_argument('--ignore-case',action='store_true');p.add_argument('--encoding',default='utf-8-sig');p.set_defaults(fn=cmd_scan_tree)
    p=sp.add_parser('remaining');p.add_argument('root');p.add_argument('--filename',default='MISSION.AC');p.add_argument('--encoding',default='utf-8-sig');p.set_defaults(fn=cmd_remaining)
    p=sp.add_parser('status');p.set_defaults(fn=lambda a:print('ASM->EDF6 AC transpiler is maintained here. RMPA conversion is separate and mandatory; runtime/native parity is not implied by transpilation.'))
    a=ap.parse_args();a.fn(a)
if __name__=='__main__': main()
