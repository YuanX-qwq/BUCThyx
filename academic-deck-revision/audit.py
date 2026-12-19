"""Inspect a real deck, optionally compare it against a page plan."""
import collections.abc
import json, sys, zipfile
from pathlib import Path
from pptx import Presentation

def walk(shapes):
    for shape in shapes:
        yield shape
        if hasattr(shape,"shapes"):
            yield from walk(shape.shapes)

def inspect(path):
    with zipfile.ZipFile(path) as z:
        if z.testzip(): raise ValueError("CRC error")
    p=Presentation(path)
    rows=[]
    for i,s in enumerate(p.slides,1):
        objects=[]
        for a in walk(s.shapes):
            text=a.text if a.has_text_frame else ""
            if a.has_table:
                text="\n".join("|".join(c.text for c in r.cells) for r in a.table.rows)
            objects.append(dict(id=a.shape_id,name=a.name,type=str(a.shape_type),
                box=[a.left,a.top,a.width,a.height],text=text,chart=a.has_chart,
                idx=a.placeholder_format.idx if a.is_placeholder else None))
        notes=s.notes_slide.notes_text_frame if s.has_notes_slide else None
        rows.append(dict(page=i,layout=str(s.slide_layout.part.partname),
            master=str(s.slide_layout.slide_master.part.partname),objects=objects,
            notes=notes.text if notes is not None else ""))
    return dict(canvas=[p.slide_width,p.slide_height],slides=rows,
        layouts=[dict(part=str(l.part.partname),name=l.name,
            slots=[[h.placeholder_format.idx,str(h.placeholder_format.type),h.left,h.top,h.width,h.height]
            for h in l.placeholders]) for master in p.slide_masters for l in master.slide_layouts])

def compare(deck,plan):
    issues=[]
    pages=deck["slides"]
    if len(plan)!=len(pages): issues.append("page count")
    for row,want in zip(pages,plan):
        i=row["page"]
        text="\n".join(o["text"] for o in row["objects"])
        if want.get("page")!=i: issues.append([i,"order"])
        for token in want.get("must",[]):
            if token not in text: issues.append([i,"missing",token])
        for token in want.get("avoid",[]):
            if token in text: issues.append([i,"unexpected",token])
        if want.get("layout") and want["layout"]!=row["layout"]: issues.append([i,"layout"])
        if want.get("notes") and not row["notes"].strip(): issues.append([i,"notes"])
        if want.get("cite") and want["cite"] not in text+"\n"+row["notes"]: issues.append([i,"citation"])
    return issues

if __name__=="__main__":
    data=inspect(sys.argv[1])
    if len(sys.argv)>3:
        data["issues"]=compare(data,json.loads(Path(sys.argv[3]).read_text(encoding="utf-8-sig")))
        print(data["issues"])
    Path(sys.argv[2]).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")

def verify_template(template,output):
    import hashlib
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    def sig(layout):
        master=layout.slide_master
        theme=master.part.part_related_by(RT.THEME)
        return tuple(hashlib.sha256(part.blob).hexdigest()
                     for part in (layout.part,master.part,theme))
    t=Presentation(template)
    p=Presentation(output)
    errors=[]
    allowed={sig(l) for m in t.slide_masters for l in m.slide_layouts}
    w,h=p.slide_width,p.slide_height
    if (w,h)!=(t.slide_width,t.slide_height): errors.append("canvas")
    for i,s in enumerate(p.slides,1):
        if sig(s.slide_layout) not in allowed: errors.append([i,"layout/master/theme"])
        for a in s.shapes:
            if None in (a.left,a.top,a.width,a.height):
                errors.append([i,a.name,"unknown bounds"])
            elif min(a.left,a.top,w-a.left-a.width,h-a.top-a.height)<-1270:
                errors.append([i,a.name,"outside"])
    return errors


def changes(before,after):
    """Compare aligned slides. Object IDs are local to one slide."""
    out=[]
    def add(i,key,a,b):
        fields=sorted(k for k in set(a)|set(b) if a.get(k)!=b.get(k))
        if fields:
            out.append(dict(page=i,id=key,fields=fields,
                            before={k:a.get(k) for k in fields},after={k:b.get(k) for k in fields}))
    from itertools import zip_longest
    for i,(a,b) in enumerate(zip_longest(before["slides"],after["slides"],fillvalue={}),1):
        add(i,"slide",{k:v for k,v in a.items() if k!="objects"},
            {k:v for k,v in b.items() if k!="objects"})
        x,y=({o["id"]:o for o in r.get("objects",[])} for r in (a,b))
        for key in sorted(set(x)|set(y)):
            add(i,key,x.get(key,{}),y.get(key,{}))
    return out


