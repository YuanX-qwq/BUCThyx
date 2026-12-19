"""Independent post-save checks; optional real LibreOffice conversion."""
import collections.abc,json,re,shutil,subprocess,sys,tempfile
from pathlib import Path
from pptx import Presentation
from audit import compare,inspect,verify_template
from adapt import digest


def norm(s):
    return "".join(s.split()).replace("\u00ad","")


def proof(template,planfile,deck,mode=None):
    deck=Path(deck).resolve()
    plan=json.loads(Path(planfile).read_text(encoding="utf-8-sig"))
    pages=plan["slides"]
    p=Presentation(deck)
    issues=verify_template(template,deck)+compare(inspect(deck),pages)
    if len(p.slides)!=plan["count"]: issues.append("count")
    if sum(w["seconds"] for w in pages)!=plan["seconds"]: issues.append("duration")
    for i,(s,w) in enumerate(zip(p.slides,pages),1):
        if not s.has_notes_slide or s.notes_slide.notes_text_frame.text!=w["notes"]:
            issues.append([i,"notes drift"])
        charts=[a.chart for a in s.shapes if a.has_chart]
        wanted=[a for a in w["items"] if a.get("kind")=="chart"]
        if len(charts)!=len(wanted): issues.append([i,"chart count"])
        for c,t in zip(charts,wanted):
            for key,attr in [("axis_min","minimum_scale"),("axis_max","maximum_scale")]:
                if key in t and getattr(c.value_axis,attr)!=t[key]: issues.append([i,"axis drift",key])
            if [[v.name,list(v.values)] for v in c.series]!=t["series"]:
                issues.append([i,"series drift"])
            if [v.label for v in c.plots[0].categories]!=list(map(str,t["categories"])):
                issues.append([i,"category drift"])
        for item in w["items"]:
            if "idx" in item and item.get("kind","text")=="text":
                try: ph=s.placeholders[item["idx"]]
                except KeyError:
                    issues.append([i,"missing placeholder",item["idx"]])
                    continue
                if "text" in item and ph.text!=item["text"]: issues.append([i,"slot content",item["idx"]])
    result=dict(deck=digest(deck),issues=issues,render_checked=False)
    if mode:
        pdf=deck.with_suffix(".pdf")
        if mode=="render":
            office=shutil.which("soffice") or shutil.which("libreoffice")
            if not office: raise RuntimeError("office renderer unavailable")
            with tempfile.TemporaryDirectory() as d:
                subprocess.run([office,"-env:UserInstallation="+Path(d).resolve().as_uri()+"/profile",
                    "--headless","--convert-to","pdf","--outdir",d,str(deck)],check=True,timeout=140)
                shutil.copyfile(Path(d)/pdf.name,pdf)
        else: pdf=Path(mode)
        def run(*args):
            return subprocess.check_output(args,timeout=90).decode("utf-8",errors="replace")
        txt=run("pdftotext","-enc","UTF-8","-layout",str(pdf),"-").split("\f")
        if txt and not txt[-1].strip(): txt.pop()
        if len(txt)!=plan["count"]: issues.append(["PDF pages",len(txt)])
        for i,(s,w,text) in enumerate(zip(p.slides,pages,txt),1):
            expected=list(w.get("must",[]))
            for a in s.shapes:
                if a.has_text_frame: expected.extend(a.text.splitlines())
                if a.has_table: expected.extend(c.text for row in a.table.rows for c in row.cells)
            for token in expected:
                if norm(token) and norm(token) not in norm(text): issues.append([i,"review PDF",token])
        prefix=deck.parent/"proof"
        run("pdftoppm","-scale-to","1440","-png",str(pdf),str(prefix))
        result.update(pdf=digest(pdf),render_checked=True,pdf_pages=len(txt))
        if shutil.which("pdffonts"): result["fonts"]=run("pdffonts",str(pdf))
    return result

if __name__=="__main__":
    r=proof(*sys.argv[1:])
    Path(sys.argv[3]).with_suffix(".proof.json").write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding="utf-8")
    print(r["issues"])


