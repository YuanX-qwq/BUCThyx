"""Build from actual template layouts and an explicit, evidence-backed page plan."""
import collections.abc
import hashlib, io, json, sys
from pathlib import Path
from pptx import Presentation
from pptx.util import Pt
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from audit import inspect, compare, verify_template, walk


def require(ok, msg):
    if not ok: raise ValueError(msg)


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def remove_samples(p):
    ids=p.slides._sldIdLst
    for item in list(ids):
        p.part.drop_rel(item.rId)
        ids.remove(item)


def place(slide,item,source,base,canvas):
    slot=None
    if "idx" in item:
        slot=slide.placeholders[item["idx"]]
        box=[slot.left,slot.top,slot.width,slot.height]
    else:
        box=[round(v*d) for v,d in zip(item["box"],canvas*2)]
    x,y,w,h=box
    require(w>0 and h>0 and min(x,y,canvas[0]-x-w,canvas[1]-y-h)>=-1270,"outside slide")
    original=None
    if "from" in item:
        page,key=item["from"]
        require(page>=1 and source is not None,"source page")
        original=next(o for o in walk(source.slides[page-1].shapes) if o.shape_id==key)
    kind=item.get("kind","text")
    if kind=="text":
        content=item["text"] if "text" in item else original.text
        shape=slot if slot is not None else slide.shapes.add_textbox(*box)
        frame=shape.text_frame
        frame.word_wrap=True
        frame.clear()
        for i,line in enumerate(content.split("\n")):
            para=frame.add_paragraph() if i else frame.paragraphs[0]
            para.text=line
            if "level" in item: para.level=item["level"]
            if "pt" in item: para.font.size=Pt(item["pt"])
    else:
        if slot is not None:
            slot._element.getparent().remove(slot._element)
        if kind=="image":
            blob=original.image.blob if original is not None else (base/item["file"]).read_bytes()
            shape=slide.shapes.add_picture(io.BytesIO(blob),x,y)
            scale=min(w/shape.width,h/shape.height)
            shape.width,shape.height=round(shape.width*scale),round(shape.height*scale)
            shape.left=x+(w-shape.width)//2
            shape.top=y+(h-shape.height)//2
        elif kind=="table":
            cells=item.get("cells")
            if cells is None:
                cells=[[c.text for c in row.cells] for row in original.table.rows]
            require(cells and cells[0] and all(len(r)==len(cells[0]) for r in cells),"ragged table")
            shape=slide.shapes.add_table(len(cells),len(cells[0]),*box)
            for i,row in enumerate(cells):
                for j,value in enumerate(row):
                    cell=shape.table.cell(i,j)
                    cell.text=str(value)
                    if "pt" in item:
                        for p in cell.text_frame.paragraphs: p.font.size=Pt(item["pt"])
        elif kind=="chart":
            data=CategoryChartData()
            data.categories=item["categories"]
            for name,values in item["series"]:
                require(len(values)==len(item["categories"]),"category mismatch")
                data.add_series(name,values)
            shape=slide.shapes.add_chart(getattr(XL_CHART_TYPE,item["chart_type"]),x,y,w,h,data)
            shape.chart.has_legend=len(item["series"])>1
            if "axis_min" in item: shape.chart.value_axis.minimum_scale=item["axis_min"]
            if "axis_max" in item: shape.chart.value_axis.maximum_scale=item["axis_max"]
            if "unit" in item: shape.chart.value_axis.axis_title.text_frame.text=item["unit"]
        else: raise ValueError(kind)
    return dict(shape=shape.shape_id,source=item.get("from"),kind=kind,slot=item.get("idx"),
                target=box,actual=[shape.left,shape.top,shape.width,shape.height],
                exception=item.get("exception"),reason=item.get("reason"))


def build(template,planfile,out,source=None):
    plan=json.loads(Path(planfile).read_text(encoding="utf-8-sig"))
    pages=plan["slides"]
    require(len(pages)==plan["count"] and pages,"slide count")
    require(sum(p["seconds"] for p in pages)==plan["seconds"],"timing")
    require(all(p["seconds"]>0 and p["evidence"] and p["notes"].strip() for p in pages),"notes or evidence")
    src=Presentation(source) if source else None
    p=Presentation(template)
    layouts={str(l.part.partname):l for m in p.slide_masters for l in m.slide_layouts}
    require(not len(p.slides) or plan.get("replace_samples") is True,"confirm template sample removal")
    remove_samples(p)
    records=[]
    for i,page in enumerate(pages,1):
        require(page["page"]==i,"page order")
        slide=p.slides.add_slide(layouts[page["layout"]])
        slots=[a["idx"] for a in page["items"] if "idx" in a]
        require(len(set(slots))==len(slots),"duplicate slot")
        objects=[place(slide,a,src,Path(planfile).parent,[p.slide_width,p.slide_height]) for a in page["items"]]
        slide.notes_slide.notes_text_frame.text=page["notes"]
        records.append(dict(page=i,objects=objects,layout=page["layout"],seconds=page["seconds"],
                            evidence=page["evidence"],claim=page.get("claim")))
    folder=Path(out)
    folder.mkdir(parents=True,exist_ok=True)
    deck=folder/"presentation.pptx"
    require(not deck.exists(),"use fresh work directory")
    p.save(deck)
    inv=inspect(deck)
    issues=compare(inv,pages)+verify_template(template,deck)
    actual=Presentation(deck)
    used=set()
    for row,page,s in zip(records,pages,actual.slides):
        shapes={o.shape_id:o for o in s.shapes}
        for obj,item in zip(row["objects"],page["items"]):
            a=shapes[obj["shape"]]
            old=None
            if obj["source"]:
                n,k=obj["source"]
                used.add((n,k))
                old=next(o for o in walk(src.slides[n-1].shapes) if o.shape_id==k)
            if obj["kind"]=="image":
                blob=old.image.blob if old is not None else (Path(planfile).parent/item["file"]).read_bytes()
                require(blob==a.image.blob,"image bytes changed")
            if obj["kind"]=="chart":
                require([c.label for c in a.chart.plots[0].categories]==list(map(str,item["categories"])),"categories")
                require([(s.name,list(s.values)) for s in a.chart.series]==[(n,v) for n,v in item["series"]],"series")
            if obj["kind"]=="table":
                cells=item.get("cells")
                if cells is None: cells=[[c.text for c in r.cells] for r in old.table.rows]
                require([[c.text for c in r.cells] for r in a.table.rows]==[list(map(str,r)) for r in cells],"table")
            if obj["kind"]=="text":
                expected=item["text"] if "text" in item else old.text
                require(a.text==expected,"text roundtrip")
                if old is not None and a.text!=old.text and not obj["reason"]:
                    issues.append([row["page"],"unexplained rewrite",obj["source"]])
    unmapped=[] if src is None else [[i,o.shape_id,o.name] for i,s in enumerate(src.slides,1)
        for o in walk(s.shapes) if (i,o.shape_id) not in used]
    result=dict(template_sha256=digest(template),source_sha256=digest(source) if source else None,
                plan_sha256=digest(planfile),deck_sha256=digest(deck),pages=records,issues=issues,
                unmapped_review=unmapped)
    (folder/"audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("issues",issues,"unmapped",len(unmapped))
    return result

if __name__=="__main__": build(*sys.argv[1:])


