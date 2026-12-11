"""Local review suggestions for a single ordered class shoot, no identity database."""
import argparse, json, math, os
from pathlib import Path
from collections import Counter
from .__main__ import scan
from shootmatch.engine import assign


def review(windows, frames, distance, change_at, tolerance=0):
    if not math.isfinite(change_at) or change_at<=0: raise ValueError('invalid trial threshold')
    timed=[{'id':k,'time_ms':t} for k,t,_ in frames if t is not None]
    result=assign(windows,timed,tolerance); owner={k:r['roll'] for r in result['rows'] for k in r['frames']}; held={x['id']:x['reason'] for x in result['holds']}; ticks=Counter(x['time_ms'] for x in timed); prev=None
    for key,t,face in sorted(frames,key=lambda x:(x[1] is None,x[1] or 0)):
        if t is None: held[key]='missing_or_invalid_capture_time'
        elif ticks[t]>1: held[key]='same_millisecond'
        elif key not in held and face is None: held[key]='face_missing_or_ambiguous'
        if key in held: prev=None; continue
        if prev is not None:
            pk,pface=prev; d=distance(pface,face); changed=d>=change_at
            if not math.isfinite(d) or changed!=(owner[pk]!=owner[key]): held[key]='face_transition_conflicts_with_roll_window'
        prev=(key,face)
    for row in result['rows']: row['frames']=[k for k in row['frames'] if k not in held]
    result['holds']=[{'id':k,'reason':r} for k,r in held.items()];return result

class Vision:
    def __init__(self):
        os.environ.setdefault('OPENCV_IO_MAX_IMAGE_PIXELS','40000000')
        import cv2, numpy as np
        self.cv=cv2;self.np=np;self.cascade=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml'); self.faces={}
        if self.cascade.empty(): raise RuntimeError('Missing OpenCV detector')
    def observe(self,key,data):
        cv=self.cv
        try:
            img=cv.imdecode(self.np.frombuffer(data,self.np.uint8),cv.IMREAD_REDUCED_GRAYSCALE_2)
            if img is None:return
            h,w=img.shape;scale=min(1,1000/max(h,w));img=cv.resize(img,(max(1,int(w*scale)),max(1,int(h*scale))))
            boxes=self.cascade.detectMultiScale(img,1.12,5,minSize=(36,36))
            if len(boxes)!=1:return
            x,y,w,h=boxes[0];self.faces[key]=cv.equalizeHist(cv.resize(img[y:y+h,x:x+w],(96,96)))
        except cv.error: return
    def distance(self,a,b):
        model=self.cv.face.LBPHFaceRecognizer_create();model.train([a],self.np.array([1],dtype=self.np.int32));return model.predict(b)[1]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder');p.add_argument('windows',type=Path);p.add_argument('--correction-ms',type=int,required=True);p.add_argument('--timezone');p.add_argument('--change-at',type=float,required=True,help='Trial LBPH distance; calibrate before pilot');p.add_argument('--tolerance-ms',type=int,default=0);a=p.parse_args();v=Vision();rows,_=scan([a.folder],a.timezone,a.correction_ms,v.observe); result=review(json.loads(a.windows.read_text(encoding='utf-8-sig')),[(r['id'],r['time_ms'],v.faces.get(r['id'])) for r in rows],v.distance,a.change_at,a.tolerance_ms);print(json.dumps(result))
if __name__=='__main__':main()
