"""Index source pages, then reconcile claims against the actual PPTX."""
import json,re,sys,subprocess,unicodedata
from pathlib import Path
from decimal import Decimal
from adapt import Presentation,digest,require
from audit import walk


def normalize(s):
    return " ".join(unicodedata.normalize("NFC",str(s)).replace("\u00ad","").split())


def contains(s,term):
    term=normalize(term)
    if not term: return False
    left=r"(?<![0-9.,+\-−])" if term[0].isdigit() else ""
    right=r"(?![0-9]|[.,][0-9])" if term[-1].isdigit() else ""
    return bool(re.search(left+re.escape(term)+right,normalize(s)))


def extract(path):
    p=Path(path)
    if p.suffix.lower()==".pdf":
        raw=subprocess.check_output(["pdftotext","-layout","-enc","UTF-8",str(p.resolve()),"-"],timeout=90)
        text=raw.decode("utf-8")
    else:
        require(p.suffix.lower() in (".txt",".md",".csv",".tsv",".json"),"unsupported source")
        text=p.read_text(encoding="utf-8-sig")
    pages=text.split("\f")
    if len(pages)>1 and not pages[-1].strip(): pages.pop()
    return pages


def save(path,data):
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")


def index(out,*paths):
    records=[]
    for path in paths:
        pages=extract(path)
        records.append(dict(file=path,sha256=digest(path),pages=[
            dict(page=i,text=t,needs_visual_review=len(normalize(t))<40,
                 anchors=[normalize(l)[:180] for l in t.splitlines() if
                          re.search(r"(?i)\b(?:fig(?:ure)?\.?|table|appendix)\s*[A-Z]?\d+|[图表]\s*\d+",l)])
            for i,t in enumerate(pages,1)]))
    save(out,records)


def check(planfile,deck,out):
    plan=json.loads(Path(planfile).read_text(encoding="utf-8-sig"))
    p=Presentation(deck)
    require(len(p.slides)==len(plan["slides"])==plan["count"],"page count")
    issues=[]
    mapping=[]
    cache={}
    used=set()
    for i,(slide,w) in enumerate(zip(p.slides,plan["slides"]),1):
        require(w["page"]==i and w["claim"] and w["role"] and w["evidence"],"missing page plan")
        objects=list(walk(slide.shapes))
        parts=[a.text for a in objects if a.has_text_frame]
        tables=[a.table for a in objects if a.has_table]
        charts=[a.chart for a in objects if a.has_chart]
        parts.extend(c.text for t in tables for r in t.rows for c in r.cells)
        notes=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        notes=notes.text if notes is not None else ""
        visible="\n".join(parts)
        if not notes.strip() or normalize(visible)==normalize(notes): issues.append([i,"notes"])
        refs=[]
        for e in w["evidence"]:
            path=Path(planfile).parent/e["file"]
            if path not in cache: cache[path]=(digest(path),extract(path))
            sha,pages=cache[path]
            n=e["page"]
            require(1<=n<=len(pages),"source page out of range")
            used.add((str(path),n))
            if e.get("sha256",sha)!=sha: issues.append([i,"changed source",e["file"]])
            if not contains(pages[n-1],e["locator"]): issues.append([i,"locator",e["locator"]])
            if not contains(pages[n-1],e["quote"]): issues.append([i,"quote",e["quote"]])
            if not contains(visible+"\n"+notes,e["cite"]): issues.append([i,"citation",e["cite"]])
            for term in e.get("visible",[]):
                if not any(contains(part,term) for part in parts): issues.append([i,"visible",term])
            for link in e.get("bindings",[]):
                token=link["value"]
                if not contains(e["quote"],token): issues.append([i,"unsupported value",token])
                if "chart" in link:
                    k,j,l=link["chart"]
                    chart=charts[k]
                    if str(chart.plots[0].categories[l].label)!=link["category"] or chart.series[j].name!=link["series"]:
                        issues.append([i,"series label",link])
                    val=chart.series[j].values[l]
                    if val is None or Decimal(str(val))!=Decimal(str(token)):
                        issues.append([i,"chart value",token,val])
                if "table" in link:
                    k,r,c=link["table"]
                    if normalize(tables[k].cell(r,c).text)!=normalize(token):
                        issues.append([i,"table value",token])
            refs.append(dict(e,sha256=sha))
        for calc in w.get("derived",[]):
            op=calc["op"]
            a,b=[Decimal(str(v)) for v in calc["args"]]
            for v in calc["args"]:
                if not any(contains(e["quote"],v) for e in refs): issues.append([i,"missing operand",v])
            if op=="difference": value=a-b
            elif op=="ratio": value=a/b
            elif op=="percent_change": value=(a-b)*100/b
            else: raise ValueError(op)
            displayed=format(value,"."+str(calc["digits"])+"f")+calc["suffix"]
            if not any(contains(part,displayed) for part in parts):
                issues.append([i,"derived mismatch",displayed])
        mapping.append(dict(page=i,derived=w.get("derived",[]),role=w["role"],claim=w["claim"],seconds=w["seconds"],
                            evidence=refs,notes=notes,limitations=w.get("limitations",[])))
    unused={str(path):[n for n in range(1,len(v[1])+1) if (str(path),n) not in used] for path,v in cache.items()}
    if sum(w["seconds"] for w in mapping)!=plan["seconds"]: issues.append("duration")
    save(out,dict(deck_sha256=digest(deck),pages=mapping,issues=issues,uncited_pages_review=unused))
    print(issues)
    return issues

if __name__=="__main__":
    if sys.argv[1]=="index": index(*sys.argv[2:])
    elif sys.argv[1]=="check": check(*sys.argv[2:])
    else: raise SystemExit("index INDEX.json PAPER.pdf ... | check PLAN.json DECK.pptx MAP.json")



