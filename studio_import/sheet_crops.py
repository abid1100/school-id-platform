"""Crop known AI-generated contact sheets into labelled test JPEGs; never production photos."""
from pathlib import Path
import json
import numpy as np
from PIL import Image


def gutters(image, axis):
    rgb=np.asarray(image.convert('RGB'),dtype=np.float64)
    # Vertical gutters use the first row's background above the shirts.
    if axis==0: rgb=rgb[:max(1,int(rgb.shape[0]*.2))]
    # White/near-white rules apply only to these sheets; borders are excluded from crops.
    rows=(rgb.min(axis=2)>=245).mean(axis=1 if axis==1 else 0)<0.97
    intervals=[]; start=None
    for index,white in enumerate(np.r_[rows,False]):
        if white and start is None: start=index
        if not white and start is not None: intervals.append((start,index)); start=None
    minimum=max(1,(image.width if axis==0 else image.height)//25)
    return [(a,b) for a,b in intervals if b-a>=minimum]

def row_gutters(image,y):
    return [gutters(image.crop((0,top,image.width,bottom)),0) for top,bottom in y]

def crop_cells(image,x,y):
    return [(col+row*len(x),x[col],y[row],{'row':row+1,'column':col+1,'box':[x[col][0],y[row][0],x[col][1],y[row][1]]}) for row in range(len(y)) for col in range(len(x))]

def prepare(files,root):
    root=Path(root);(root/'images').mkdir(parents=True,exist_ok=True);manifest=[]
    for sheet,source in enumerate(files,1):
        with Image.open(source) as image:
            y=gutters(image,1);xs=row_gutters(image,y)
            if any(len(x) not in (3,4) for x in xs) or len(y)!=3: raise ValueError(f'Unexpected grid in {source.name}: {[len(x) for x in xs]} rows')
            cells=[(index,(left,right),y[row],{'row':row+1,'column':col+1,'box':[left,y[row][0],right,y[row][1]]}) for row,x in enumerate(xs) for index,(col,(left,right)) in enumerate(enumerate(x),start=sum(len(z) for z in xs[:row]))]
            for index,(left,right),(top,bottom),position in cells:
                # Reviewer-provided hypothesis: each horizontal run forms a student's takes.
                pupil=f'P{sheet:02d}-{position[chr(114)+chr(111)+chr(119)] :02d}';key=f'S{sheet:02d}C{index+1:02d}'
                path=root/'images'/(key+'.jpg');image.crop((left,top,right,bottom)).convert('RGB').save(path,'JPEG',quality=95)
                manifest.append({'id':key,'file':path.name,'source_file':source.name,'source_sha256':__import__('hashlib').sha256(Path(source).read_bytes()).hexdigest(),**position,'student_hypothesis':pupil,'take':position['column']})
    (root/'crops.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8');return manifest
