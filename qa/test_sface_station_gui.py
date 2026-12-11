"""Drive actual Tk controls with synthetic input and a disposable save directory."""
import json,tempfile,sys,tkinter as tk
from unittest.mock import patch
from pathlib import Path
from tkinter import ttk
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from studio_import.station import gui
from shoot.manifest import parse_manifest

def main():
 with tempfile.TemporaryDirectory() as d:
  f=Path(d)/'sets.json';m=Path(d)/'times.json';real=tk.Tk.mainloop;errors=[]
  def loop(app):
   def walk(w):
    yield w
    for c in w.winfo_children():yield from walk(c)
   buttons={w.cget('text'):w for w in walk(app) if isinstance(w,ttk.Button)};lst=next(w for w in walk(app) if isinstance(w,tk.Listbox));buttons['Open portrait folder'].invoke()
   def check():
    if lst.size()==0:return app.after(100,check)
    try:
     assert lst.size()==47;lst.selection_clear(0,'end');lst.selection_set(1);buttons['Split / merge before selected photo'].invoke();buttons['Export reviewed sets'].invoke();buttons['Export timing manifest'].invoke();rows=json.loads(f.read_text())['frames'];times=parse_manifest(m.read_bytes(),'json',7);assert len(rows)==len(times)==47 and [x['id'] for x in rows]==[x['id'] for x in times] and all(x['time_ms'] is not None for x in times);assert rows[0]['candidate_set']!=rows[1]['candidate_set'];print('GUI: 47 portraits, corrected boundary, local review and 47 calibrated backend-readable timestamps')
    except Exception as e:errors.append(e)
    finally:app.destroy()
   app.after(100,check);app.after(90000,app.destroy);real(app)
  with patch('tkinter.Tk.mainloop',loop),patch('tkinter.filedialog.askdirectory',return_value=str(root/'photo-eval/rehearsal-images')),patch('tkinter.filedialog.asksaveasfilename',side_effect=[str(f),str(m)]),patch('tkinter.simpledialog.askinteger',side_effect=[0,7]):gui()
  if errors:raise errors[0]
  assert m.exists()
if __name__=='__main__':main()
