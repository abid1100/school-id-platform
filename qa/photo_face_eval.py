from pathlib import Path
import itertools,json,sys,time
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_import.faces import FaceLab

def pairs(rows):
 return [(a,b) for a,b in itertools.combinations(rows,2) if a['source_file']==b['source_file']]
def scores(rows,vectors):
 return [(float(np.dot(vectors[a['id']],vectors[b['id']])),a['student_hypothesis']==b['student_hypothesis'],a['id'],b['id']) for a,b in pairs(rows)]
def confusion(scored,threshold):
 errors=[{'left':a,'right':b,'same_group':same,'score':s,'type':'false_split' if same else 'false_merge'} for s,same,a,b in scored if (s>=threshold)!=same]
 same_n=sum(x[1] for x in scored); diff_n=len(scored)-same_n; errors_n=len(errors)
 return {'false_merges':sum(e['type']=='false_merge' for e in errors),'false_splits':sum(e['type']=='false_split' for e in errors),'same_pairs':same_n,'different_pairs':diff_n,'errors':errors,'balanced_accuracy':1-.5*((sum(e['type']=='false_split' for e in errors)/same_n if same_n else 0)+(sum(e['type']=='false_merge' for e in errors)/diff_n if diff_n else 0))}
def threshold(scored):
 values=sorted(set(s for s,*_ in scored)); candidates=[values[0]-1]+[(a+b)/2 for a,b in zip(values,values[1:])]+[values[-1]+1]
 return max(candidates,key=lambda t:(confusion(scored,t)['balanced_accuracy'],t))
root=Path(__file__).resolve().parents[1];rows=json.loads((root/'photo-eval/crops.json').read_text());lab=FaceLab(root/'model_assets');result={'scope':'AI-generated crops; manual group hypotheses; not evidence for real-school accuracy','models':{}}
for engine in ['sface','auraface']:
 started=time.perf_counter();vectors={};missed=[]
 for row in rows:
  found=lab.embed((root/'photo-eval/images'/row['file']).read_bytes(),engine)['faces']
  if len(found)!=1: missed.append({'id':row['id'],'faces':len(found)})
  else:vectors[row['id']]=found[0]['embedding']
 scored=scores(rows,vectors);holdout=[]
 for sheet in sorted(set(r['source_file'] for r in rows)):
  test=[s for s in scored if any(r['source_file']==sheet and r['id'] in s[2:] for r in rows)];train=[s for s in scored if s not in test];t=threshold(train);holdout.append({'sheet':sheet,'train_threshold':t,'result':confusion(test,t)})
 result['models'][engine]={'elapsed_seconds':round(time.perf_counter()-started,3),'detected_one_face':len(vectors),'missed_or_multiple':missed,'official_sface_threshold_result':confusion(scored,.363) if engine=='sface' else None,'held_out_sheets':holdout,'adjacent_transitions':confusion(scores(rows[:1]+rows[1:],vectors),.363) if False else None}
 if not missed:
  adjacent=[s for s in scored if int(s[3][-2:])-int(s[2][-2:])==1 and s[2][:3]==s[3][:3]]
  result['models'][engine]['adjacent_transitions']={'at_official_threshold' if engine=='sface' else 'at_global_optimum':confusion(adjacent,.363 if engine=='sface' else threshold(scored))}
(root/'photo-eval/results.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:{x:v[x] for x in ['elapsed_seconds','detected_one_face','missed_or_multiple','official_sface_threshold_result','held_out_sheets','adjacent_transitions']} for k,v in result['models'].items()},indent=2))