from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from studio_import.sheet_crops import prepare
base=Path(__file__).resolve().parents[1];root=base/'photo-eval';source=Path.home()/'Downloads';files=[source/n for n in ['Boys_posing_for_ID_photos_1960b565_2K.png','Students_posing_for_ID_photos_da70912e_2K.png','Schoolboys_posing_for_ID_portraits_c807b6b4_2K.png','Schoolboys_posing_for_ID_photos_9ddc5c08_2K.png','Schoolboys_in_uniform_portraits_acd5d6c9_2K.png']]
rows=prepare(files,root);assert len(rows)==47
canvas=Image.new('RGB',(8*180,6*235),'white');draw=ImageDraw.Draw(canvas)
for i,row in enumerate(rows):
 with Image.open(root/'images'/row['file']) as im:
  im.thumbnail((170,198));x=(i%8)*180;y=(i//8)*235;canvas.paste(im,(x,y+24));draw.text((x,y),row['id']+' '+row['student_hypothesis'],fill='black')
canvas.save(root/'numbered-crops.jpg',quality=90);print(json.dumps({'crops':len(rows),'group_hypothesis':sorted({r['student_hypothesis'] for r in rows}),'root':str(root)},indent=2))