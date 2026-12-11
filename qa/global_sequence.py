from pathlib import Path
import json,csv,sys
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from studio_import.sequence import dips
from studio_import.faces import FaceLab
p=root/'photo-eval';manifest=json.loads((p/'crops.json').read_text());models=json.loads((p/'results.json').read_text())['models'];lab=FaceLab(root/'model_assets');out=[dict(left=i,right=i+1) for i in range(1,len(manifest))];assert len(out)==46
for engine in models:
    vectors=[]
    for r in manifest:
        faces=lab.embed((p/'images'/r['file']).read_bytes(),engine)['faces'];assert len(faces)==1;vectors.append(faces[0]['embedding'])
    scores=[float(np.dot(a,b)) for a,b in zip(vectors,vectors[1:])];flags=dips(scores,.09);cuts={x['sheet']:x['train_threshold'] for x in models[engine]['held_out_sheets']}
    for j,row in enumerate(out):
        row[engine+'_cosine']=scores[j];row[engine+'_baseline']=scores[j]<cuts[manifest[j]['source_file']];row[engine+'_dip']=flags[j]
# Context-only consensus: no sheet, roll or target group count in this rule.
for row in out:row['review_break']=row['sface_dip'] and row['auraface_dip']
groups=json.loads((p/'confirmed-groups-28-47.json').read_text())['groups'];labels={n:k for k,g in enumerate(groups) for n in g}
for row in out:
 a,b=row['left'],row['right'];row['confirmed_break']=labels[a]!=labels[b] if a in labels and b in labels else ''
with (p/'global-adjacent.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=out[0]);w.writeheader();w.writerows(out)
for key in ['sface_baseline','auraface_baseline','sface_dip','auraface_dip','review_break']:
 print(key,[r['left'] for r in out if r[key]],'missed',[r['left'] for r in out if r['confirmed_break'] is True and not r[key]],'extra',[r['left'] for r in out if r['confirmed_break'] is False and r[key]])
