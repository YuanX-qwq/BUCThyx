"""Guarded local edits. Preserve unaffected runs and audit object-level deltas."""
import collections.abc, hashlib, json, sys
from pathlib import Path
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.shapes import MSO_SHAPE_TYPE
from audit import walk, inspect, compare, changes
from adapt import require, digest


def fingerprint(path):
    p=Presentation(path)
    result={}
    for i,s in enumerate(p.slides,1):
        for a in walk(s.shapes):
            if a.shape_type==MSO_SHAPE_TYPE.GROUP: continue
            h=hashlib.sha256(a._element.xml.encode())
            if a.has_chart:
                part=a.chart.part
                h.update(part.blob)
                for rel in part.rels.values():
                    if not rel.is_external: h.update(rel.target_part.blob)
            if a.shape_type==MSO_SHAPE_TYPE.PICTURE:
                h.update(a.image.blob)
            result[i,a.shape_id]=h.hexdigest()
        notes=s.notes_slide.notes_text_frame if s.has_notes_slide else None
        result[i,"notes"]=notes.text if notes is not None else ""
    return result


def changed_keys(before,after):
    a,b=fingerprint(before),fingerprint(after)
    return {k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)}


def replace_span(frame,old,new):
    require(old and old!=new and "\n" not in new,"use a single nonempty search span")
    hits=[]
    for p in frame.paragraphs:
        text="".join(r.text for r in p.runs)
        if old in text:
            require(p.text==text and text.count(old)==1,"ambiguous or structured text")
            hits.append((p,text.index(old),text))
    require(len(hits)==1,"expected one matching paragraph")
    p,start,text=hits[0]
    stop=start+len(old)
    pos=0
    for r in p.runs:
        end=pos+len(r.text)
        if pos<stop and end>start:
            r.text=r.text[:max(0,start-pos)]+(new if pos<=start else "")+r.text[max(0,stop-pos):]
        pos=end
    require(p.text==text.replace(old,new,1),"unexpected text mutation")


def series(chart):
    return dict(categories=[x.label for x in chart.plots[0].categories],
                series=[[x.name,list(x.values)] for x in chart.series])


def edit(source,planfile,folder):
    plan=json.loads(Path(planfile).read_text(encoding="utf-8-sig"))
    deck=Presentation(source)
    pages=plan["slides"]
    require(len(deck.slides)==len(pages)==plan["count"],"wrong count for in-place mode")
    require(sum(p["seconds"] for p in pages)==plan["seconds"],"time mismatch")
    allowed=set()
    log=[]
    expected={}
    for i,(page,slide) in enumerate(zip(pages,deck.slides),1):
        require(page["page"]==i and page["seconds"]>0 and page["evidence"],"page evidence or order")
        shapes={s.shape_id:s for s in walk(slide.shapes)}
        for op in page.get("edits",[]):
            key=op["id"]
            require(op["reason"] and op["source"],"edit without evidence")
            allowed.add((i,key))
            a=shapes[key]
            old,new=op["old"],op["new"]
            if op.get("kind")=="chart":
                require(series(a.chart)==old and old!=new,"chart source mismatch")
                data=CategoryChartData()
                data.categories=new["categories"]
                for label,values in new["series"]:
                    require(len(values)==len(data.categories),"wrong series length")
                    data.add_series(label,values)
                a.chart.replace_data(data)
                expected[i,key,"chart"]=new
            else:
                cell=tuple(op["cell"]) if "cell" in op else None
                frame=a.table.cell(*cell).text_frame if cell is not None else a.text_frame
                replace_span(frame,old,new)
                expected[i,key,cell]=frame.text
            log.append(dict(page=i,**op))
        nt=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        original=nt.text if nt is not None else ""
        if page.get("notes",original)!=original:
            require(page.get("notes_reason"),"state why notes change")
            slide.notes_slide.notes_text_frame.text=page["notes"]
            allowed.add((i,"notes"))
            log.append(dict(page=i,id="notes",old=original,new=page["notes"],reason=page["notes_reason"]))
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    dst=folder/"presentation.pptx"
    require(not dst.exists(),"choose a new version directory")
    deck.save(dst)
    check=Presentation(dst)
    for (i,key,field),value in expected.items():
        a=next(x for x in walk(check.slides[i-1].shapes) if x.shape_id==key)
        actual=series(a.chart) if field=="chart" else a.table.cell(*field).text if field is not None else a.text
        require(actual==value,"readback mismatch")
    delta=changed_keys(source,dst)
    inv=inspect(dst)
    issues=compare(inv,pages)
    for k in delta^allowed: issues.append([*k,"unexpected change or missing edit"])
    result=dict(source_sha256=digest(source),output_sha256=digest(dst),plan_sha256=digest(planfile),
                changes=changes(inspect(source),inv),operations=log,issues=issues,
                pages=[dict(page=i,changed=sorted([k for n,k in delta if n==i],key=str),
                            seconds=p["seconds"],evidence=p["evidence"]) for i,p in enumerate(pages,1)])
    (folder/"edit-log.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("edit issues",issues)
    return result

if __name__=="__main__": edit(*sys.argv[1:])

