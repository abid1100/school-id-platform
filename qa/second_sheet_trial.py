from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np, csv,zipfile,sys
base=Path(__file__).resolve().parents[1];sys.path.insert(0,str(base))
from studio_import.faces import FaceLab
from studio_import.sequence import dips
from studio_import.sheet_crops import gutters,row_gutters
src=Path.home()/'AppData/Local/hermes/cache/documents/native-inputs';out=base/'photo-eval-batch2';out.mkdir(exist_ok=True);lab=FaceLab(base/'model_assets');pics=[];vec={k:[] for k in ['sface','auraface']};sheet=Image.new('RGB',(9*96,5*118),'white');draw=ImageDraw.Draw(sheet)
for i,key in enumerate(['19b7a61b','0a4e59c8','3c58097b','a2a97289','c9043805']):
 f,=src.glob('*/*'+key+'_2K.png');im=Image.open(f).convert('RGB');ys=gutters(im,1);xs=row_gutters(im,ys);assert len(ys)==3 and all(len(z)==3 for z in xs),(ys,xs)
 for (t,b),xx in zip(ys,xs):
  for l,r in xx:
   n=len(pics)+1; crop=im.crop((l,t,r,b));p=out/f'{n:02}.jpg';crop.save(p,quality=95);pics.append(p);crop.thumbnail((96,96));x=(n-1)%9*96;y=i*118;sheet.paste(crop,(x,y));draw.text((x+2,y+97),str(n),fill='black')
   for k in vec:
    faces=lab.embed(p.read_bytes(),k)['faces'];assert len(faces)==1,(n,len(faces));vec[k].append(faces[0]['embedding'])
sheet.save(out/'numbered.jpg');rows=[{'left':i,'right':i+1} for i in range(1,len(pics))];assert len(rows)==44
for k,v in vec.items():
 scores=[float(np.dot(a,b)) for a,b in zip(v,v[1:])];flags=dips(scores,.09);print(k,[i+1 for i,x in enumerate(flags) if x]);
 for row,s,flag in zip(rows,scores,flags):row[k]=s;row[k+'_break']=flag
with (out/'pairs.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
g=[[1]]
for row in rows:
 if row['sface_break'] and row['auraface_break']:g.append([])
 g[-1].append(row['right'])
print('consensus',g);assert sum(g,[])==list(range(1,46))
with zipfile.ZipFile(out/'batch2.zip','w') as z:
 for p in pics+[out/'pairs.csv',out/'numbered.jpg']:z.write(p,p.name)
with zipfile.ZipFile(out/'batch2.zip') as z:assert len(z.namelist())==47 and z.testzip() is None
