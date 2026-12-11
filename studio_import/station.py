"""Offline SFace sequence review for one folder in operator-confirmed filename order."""
from pathlib import Path
import csv, hashlib, io, os, stat, re
from .__main__ import local_folder, plain
from .sequence import dips


def analyze(folder):
    from PIL import Image
    import cv2, numpy as np
    folder=local_folder(str(folder)); files=[]
    for i,p in enumerate(folder.iterdir()):
        if i>=4096: raise ValueError('Too many folder entries')
        if p.suffix.lower() in ('.jpeg','.jpg'): files.append(p)
    if not 1<=len(files)<=300: raise ValueError('Choose a folder with 1–300 JPEGs')
    files.sort(key=lambda p:([int(s) if s.isdigit() else s.casefold() for s in re.split(r'(\d+)',p.name)],p.name)); assets=Path(__file__).resolve().parents[1]/'model_assets/opencv'
    det=cv2.FaceDetectorYN.create(str(assets/'yunet.onnx'),'',(320,320),score_threshold=.7);rec=cv2.FaceRecognizerSF.create(str(assets/'sface.onnx'),'');rows=[];vectors=[];total=0
    for p in files:
        row=dict(file=p.name,id=f'frame-{len(rows)+1:03d}',thumb=None,hold='',split=False,time_ms=None);rows.append(row);vec=None
        try:
            info=p.lstat();total+=info.st_size
            if total>512*1024**2: raise OverflowError('Batch exceeds 512 MiB')
            if not plain(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>32*1024**2: raise ValueError('Unavailable or oversized file')
            with p.open('rb') as f: data=f.read(info.st_size+1)
            if len(data)!=info.st_size: raise ValueError('Changed during import')
            row['sha256']=hashlib.sha256(data).hexdigest()
            from .exif import capture_time,Held
            try: row['time_ms']=capture_time(data,None,0)[0]
            except Held: pass
            with Image.open(io.BytesIO(data)) as im:
                if im.format!='JPEG' or im.width*im.height>40000000: raise ValueError('Unsupported image dimensions or type')
                im.thumbnail((960,960));rgb=im.convert('RGB');a=np.ascontiguousarray(np.asarray(rgb)[:,:,::-1]);rgb.thumbnail((220,220));row['thumb']=rgb
            det.setInputSize((a.shape[1],a.shape[0]));_,faces=det.detect(a)
            if faces is None or len(faces)!=1: raise ValueError('Expected one detectable face')
            v=rec.feature(rec.alignCrop(a,faces[0])).flatten().astype(float);norm=np.linalg.norm(v)
            if not np.isfinite(norm) or norm<=0: raise ValueError('Invalid face score')
            vec=v/norm
        except (ValueError,OSError,cv2.error,Image.DecompressionBombError) as e: row['hold']=str(e) if isinstance(e,ValueError) else 'Unreadable image'
        vectors.append(vec)
    start=0
    while start<len(rows):
        if vectors[start] is None: start+=1;continue
        end=start+1
        while end<len(rows) and vectors[end] is not None:end+=1
        rows[start]['split']=True
        for j,flag in enumerate(dips([float(vectors[i]@vectors[i+1]) for i in range(start,end-1)],.09),start+1): rows[j]['split']=flag
        start=end
    return rows


def listing(rows):
    group=0
    for i,row in enumerate(rows):
        if row['hold']: yield None;continue
        if i==0 or rows[i-1]['hold'] or row['split']:group+=1
        yield group


def save(rows,path):
    # Exclusive creation protects a previous review from accidental overwrite.
    import json
    items=[dict(id=r['id'],file=r['file'],sha256=r.get('sha256'),candidate_set=g,hold=r['hold'] or None) for r,g in zip(rows,listing(rows))];payload=dict(schema='studio.sface-review.v1',order='natural filename',status='candidate sets only; not a roll or print authorization',frames=items)
    with open(path,'x',encoding='utf8') as f:json.dump(payload,f,ensure_ascii=False,indent=2)


def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    from PIL import ImageTk
    from concurrent.futures import ThreadPoolExecutor
    app=tk.Tk();app.title('School ID · SFace Studio');app.geometry('870x590');pool=ThreadPoolExecutor(1);rows=[];photos=[]
    bar=ttk.Frame(app,padding=12);bar.pack(fill='x');status=tk.StringVar(value='Choose one class in capture order. Files are sorted by filename (2 before 10).');ttk.Label(app,textvariable=status,wraplength=800).pack(anchor='w',padx=16);pane=ttk.Frame(app,padding=12);pane.pack(fill='both',expand=True);lst=tk.Listbox(pane,width=42,exportselection=False);lst.pack(side='left',fill='both',expand=True);side=ttk.Frame(pane);side.pack(side='right',fill='both',expand=True);label=ttk.Label(side);label.pack(pady=16);detail=ttk.Label(side,wraplength=340);detail.pack();
    def show(*args):
        if not lst.curselection():return
        i=lst.curselection()[0];r=rows[i];photos.clear();img=ImageTk.PhotoImage(r['thumb']) if r['thumb'] else None;photos.append(img);label.configure(image=img or '');detail.configure(text=r['hold'] or 'Candidate portrait · verify against class roster')
    def refresh(i=0):
        lst.delete(0,'end');groups=list(listing(rows));
        for g,r in zip(groups,rows):lst.insert('end',('Hold' if g is None else 'Set '+str(g))+'   ·   '+r['file'])
        lst.selection_set(i);lst.see(i);show();status.set(f'{len(rows)} files · {max((g for g in groups if g),default=0)} candidate sets · {groups.count(None)} held. Check the order before exporting.')
    def pick():
        d=filedialog.askdirectory(title='Choose one class · filenames must follow capture order');
        if not d:return
        rows.clear();lst.delete(0,'end');label.configure(image='');detail.configure(text='');op.state(['disabled']);status.set('Comparing adjacent portraits locally…');future=pool.submit(analyze,d)
        def done():
            if not future.done():app.after(100,done);return
            op.state(['!disabled'])
            try:rows.extend(future.result());refresh()
            except Exception as e:status.set('Import failed');messagebox.showerror('Import failed',str(e))
        app.after(100,done)
    def toggle():
        if not lst.curselection():return
        i=lst.curselection()[0];
        if i and not rows[i]['hold'] and not rows[i-1]['hold']:rows[i]['split']=not rows[i]['split'];refresh(i)
    def manifest():
        if not rows:return
        from tkinter.simpledialog import askinteger
        from collections import Counter
        import json
        delta=askinteger('Camera calibration','Measured tablet UTC minus camera UTC, in milliseconds. Enter 0 only if synchronized.',parent=app)
        if delta is None:return
        counts=Counter(r['time_ms'] for r in rows);seen=Counter(r.get('sha256') for r in rows)
        session=askinteger('Bind export','Session number shown on the matching class studio page:',minvalue=1,parent=app)
        if session is None:return
        items=[]
        for row,g in zip(rows,listing(rows)):
            t=row['time_ms'];good=not row['hold'] and t is not None and counts[t]==1 and seen[row.get('sha256')]==1 and 0<=t+delta<2**53
            items.append({'id':row['id'],'set':g,'time_ms':t+delta if good else None})
            if row.get('sha256'): items[-1]['sha256']=row['sha256']
        f=filedialog.asksaveasfilename(defaultextension='.json',initialfile='timing-manifest.json')
        if f:
            try:
                with open(f,'x',encoding='utf8') as out:json.dump({'schema':'studio.review.v1','session':session,'frames':items},out,separators=(',',':'))
                status.set('Timing manifest saved. Upload to the matching ended studio session; missing or uncertain times remain held.')
            except OSError as e:messagebox.showerror('Not saved',str(e))
    def export():
        if not rows:return
        f=filedialog.asksaveasfilename(defaultextension='.json',initialfile='candidate-sets.json');
        if f:
            try:save(rows,f);status.set('Saved local candidate sets. No roll or print status changed.')
            except OSError as e:messagebox.showerror('Not saved',str(e))
    op=ttk.Button(bar,text='Open portrait folder',command=pick);op.pack(side='left');ttk.Button(bar,text='Export timing manifest',command=manifest).pack(side='right');ttk.Button(bar,text='Split / merge before selected photo',command=toggle).pack(side='left',padx=8);ttk.Button(bar,text='Export reviewed sets',command=export).pack(side='right');lst.bind('<<ListboxSelect>>',show);app.mainloop();pool.shutdown(wait=False)
if __name__=='__main__':gui()
