from pathlib import Path
from datetime import datetime,timedelta,timezone
import json,sys
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_import.__main__ import scan
from shootmatch.engine import assign
root=Path(__file__).resolve().parents[1];rows=json.loads((root/'photo-eval/crops.json').read_text());folder=root/'photo-eval/rehearsal-images';folder.mkdir(exist_ok=True)
base=datetime(2040,1,1,10,tzinfo=timezone(timedelta(hours=5,minutes=30)));groups={};frames=[];windows=[]
for row in rows:
 roll=int(row['student_hypothesis'][1:3])*3-3+int(row['student_hypothesis'][-2:]);groups.setdefault(roll,[]).append(row)
for roll,group in groups.items():
 start=base+timedelta(seconds=(roll-1)*10);times=[]
 for take,row in enumerate(group):
  at=start+timedelta(seconds=take);milliseconds=int(at.timestamp()*1000);times.append(milliseconds);frames.append({'id':row['id'],'time_ms':milliseconds,'student_hypothesis':row['student_hypothesis']})
  with Image.open(root/'photo-eval/images'/row['file']) as im:
   exif=im.getexif();exif[270]='AI-generated synthetic test copy';exif[0x8769]={0x9003:at.strftime('%Y:%m:%d %H:%M:%S'),0x9291:'000',0x9011:'+05:30'};im.save(folder/row['file'],exif=exif,quality=95)
 windows.append({'roll':roll,'start_ms':times[0]-500,'end_ms':times[-1]+500})
expected={f['id']:f['time_ms'] for f in frames};windows[-1]['end_ms']=frames[-1]['time_ms']-50
observed,notes=scan([str(folder)],None,0)
ids=[p.stem for p in sorted(folder.glob('*.jpg'))]; assert len(ids)==len(observed)==len(expected)==47 and not notes
for r in observed: r['id']=ids[int(r['id'].split('-')[-1])-1]
assert {r['id']:r['time_ms'] for r in observed}==expected, 'EXIF timestamp mismatch'
review=assign(windows,observed,tolerance_ms=100);holds=review['holds'];assert holds==[{'id':frames[-1]['id'],'reason':'uncertain_boundary'}],holds
for row in review['rows']: assert row['frames']==[f['id'] for f in frames if f['id']!=frames[-1]['id'] and f['student_hypothesis']==groups[row['roll']][0]['student_hypothesis']]
(root/'photo-eval/timing-rehearsal.json').write_text(json.dumps({'time_status':'Simulated, not evidence from a camera or a real shoot','timezone':'+05:30','base':base.isoformat(),'exif_frames_read_back':len(observed),'assigned':sum(len(x['frames']) for x in review['rows']),'deliberate_early_done':frames[-1]['id'],'holds':holds,'review':review},indent=2));print(json.dumps({k:v for k,v in json.loads((root/'photo-eval/timing-rehearsal.json').read_text()).items() if k!='review'},indent=2))