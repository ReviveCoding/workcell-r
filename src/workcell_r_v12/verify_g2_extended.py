from __future__ import annotations
from pathlib import Path
import hashlib,json
import numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parent
R=ROOT/'results'
checks=[]
def ck(name,cond,detail=None):
 checks.append({'name':name,'pass':bool(cond),'detail':detail});
 if not cond: raise AssertionError(f'{name}: {detail}')
def sha(p):
 h=hashlib.sha256();
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
# formal global
fg=pd.read_csv(R/'g2_feasibility_formal/feasibility_rows.csv')
ck('formal_global_rows',len(fg)==1200,len(fg))
ck('formal_global_unique',not fg.duplicated(['parent','domain','policy']).any())
g=fg[fg.domain.isin(['nominal','joint_shift'])].groupby('policy').completed.sum().to_dict()
ck('formal_global_known_zero',g=={'F0_global_reference':0,'FEXP_expanded_library':0},g)
# factorial
fa=pd.read_csv(R/'g2_qualification_factorial/rows.csv')
ck('factorial_rows',len(fa)==640,len(fa));ck('factorial_unique',not fa.duplicated(['parent','domain','combo']).any())
s=fa.groupby('combo').completed.sum().to_dict()
ck('factorial_MAT',s.get('MA-T')==9,s.get('MA-T'));ck('factorial_MAST',s.get('MAST')==9,s.get('MAST'))
# formal qualified
fq=pd.read_csv(R/'g2_formal_qualified/rows.csv')
ck('formal_qualified_rows',len(fq)==1200,len(fq));ck('formal_qualified_unique',not fq.duplicated(['parent','domain','arm']).any())
k=fq[fq.domain!='out_of_bounds'].groupby('arm').agg(n=('parent','count'),c=('completed','sum'),f=('failed','sum')).to_dict('index')
ck('qualified_known_MAT',k['MA-T']=={'n':400,'c':72,'f':0},k['MA-T']);ck('qualified_known_MAST',k['MAST']=={'n':400,'c':76,'f':0},k['MAST'])
# control
co=pd.read_csv(R/'g2_control_search/rows.csv');ck('control_rows',len(co)==540,len(co));ck('control_known_zero',int(co[co.domain!='out_of_bounds'].completed.sum())==0,int(co[co.domain!='out_of_bounds'].completed.sum()))
# sensing
se=pd.read_csv(R/'g2_sensing_geometry/rows.csv');ck('sensing_rows',len(se)==300,len(se));ck('sensing_known_zero',int(se[se.domain!='out_of_bounds'].completed.sum())==0)
# dual
du=pd.read_csv(R/'g2_dual_envelope/rows.csv');ck('dual_rows',len(du)==300,len(du));ck('dual_known_zero',int(du[du.domain!='out_of_bounds'].completed.sum())==0)
# backup sweep
bs=pd.read_csv(R/'g2_backup_capability_sweep/rows.csv');ck('backup_rows',len(bs)==600,len(bs));ck('backup_all_zero',int(bs.completed.sum())==0)
# box diagnostic
bd=pd.read_csv(R/'g2_box_guard_diagnostic/paired.csv');ck('box_pairs',len(bd)==40,len(bd));ck('box_no_margin_loss',float(bd.margin_gain.min())>=-1e-12,float(bd.margin_gain.min()))
# no NaN on core outcomes
for name,df in [('global',fg),('factorial',fa),('qualified',fq),('control',co),('sensing',se),('dual',du),('backup',bs)]:
 ck(f'{name}_outcomes_nonnull',df.outcome.notna().all())
files=[]
for d in ['g2_feasibility_formal','g2_qualification_factorial','g2_formal_qualified','g2_control_search','g2_sensing_geometry','g2_dual_envelope','g2_backup_capability_sweep','g2_box_guard_diagnostic']:
 for p in sorted((R/d).glob('*')):
  if p.is_file():files.append({'path':str(p.relative_to(ROOT.parent)),'bytes':p.stat().st_size,'sha256':sha(p)})
out={'status':'PASS','checks':checks,'files':files,'counts':{'checks':len(checks),'files':len(files)}}
(R/'g2_extended_verification.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out['counts'],indent=2))
