#!/usr/bin/env python3
"""Build EDF4.1 mission audio resources from user-owned EDF4.1 + EDF6 inputs, one group at a time."""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'pylib'));sys.path.insert(0,str(HERE/'tools'))
import edf41_sounds as s

def sha(b):return hashlib.sha256(bytes(b)).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--edf6',required=True);ap.add_argument('--edf41',required=True);ap.add_argument('--out',type=Path,required=True);a=ap.parse_args()
 a.out.mkdir(parents=True,exist_ok=True);summary={'schema':'EDF41_AUDIO_R5_BUILD_V1','groups':[]};failed=False
 for group in s.GROUPS:
  row={'group':group,'planned':s.GROUPS[group]}
  try:
   miss=s.missing(group,a.edf6,a.edf41)
   if miss:raise RuntimeError('missing sources: '+', '.join(miss))
   bad=s.corrupt(group,a.edf6,a.edf41)
   if bad:raise RuntimeError('source integrity: '+'; '.join(bad))
   files=s.make(group,a.edf6,a.edf41);written=[]
   if set(files)!=set(s.GROUPS[group]):raise RuntimeError(f'output set mismatch: {sorted(files)}')
   for rel,data in files.items():
    p=a.out/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);written.append({'path':rel,'bytes':len(data),'sha256':sha(data)})
   row.update({'status':'PASS','written':written})
  except Exception as e:
   row.update({'status':'FAIL','error':f'{type(e).__name__}: {e}'});failed=True;summary['groups'].append(row);break
  summary['groups'].append(row)
 summary['status']='FAIL' if failed else 'PASS';summary['group_pass']=sum(x['status']=='PASS' for x in summary['groups']);summary['output_count']=sum(len(x.get('written',[])) for x in summary['groups'])
 (a.out/'AUDIO_BUILD_SUMMARY.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps({k:summary[k] for k in ['status','group_pass','output_count']},indent=2));return 1 if failed else 0
if __name__=='__main__':raise SystemExit(main())
