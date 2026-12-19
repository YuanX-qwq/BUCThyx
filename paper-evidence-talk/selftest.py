"""Synthetic source, optional PDF with the same page breaks. No formal answers."""
import sys,json
from pathlib import Path
from adapt import Presentation,build
from audit import inspect,compare
from evidence import check,index,save,contains
from pptx.chart.data import CategoryChartData

out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=False)
text=["Timing comparison\nQuestion: Which run finished sooner?\nMethod: One observation per run.",
      "Table 1. Elapsed time\nRun A: 12 ms\nRun B: 9 ms\nLimitations: No replication."]
paper=out/"paper.txt"
paper.write_text("\f".join(text),encoding="utf-8")
if len(sys.argv)>2: paper=Path(sys.argv[2]).resolve()
index(out/"index.json",str(paper))
t=Presentation()
t.save(out/"template.pptx")
def ref(page,locator,quote,visible,bindings=None):
    return dict(file=paper.name if paper.parent==out else str(paper),page=page,locator=locator,
                quote=quote,visible=visible,cite=f"p. {page}",bindings=bindings or [])
slides=[
 dict(page=1,role="question",claim="Compare two timed runs",seconds=12,
      layout=str(t.slide_layouts[0].part.partname),must=["Timing comparison"],
      notes="Which observation was shorter? Each run was measured once (p. 1).",
      evidence=[ref(1,"Timing comparison","Method: One observation per run.",["Timing comparison"])],
      items=[dict(idx=0,text="Timing comparison"),dict(idx=1,text="One observation per run")]),
 dict(page=2,role="result",claim="B was 3 ms faster in this pair",seconds=28,
      layout=str(t.slide_layouts[3].part.partname),must=["12","9","Time (ms)"],
      notes="Table 1 (p. 2) gives 12 minus 9 = 3 ms. Compare the two bars from zero.",
      evidence=[ref(2,"Table 1",f"Run {label}: {value} ms",[str(value)],
            [dict(value=str(value),table=[0,i+1,1],chart=[0,0,i],category=label,series="Time")])
            for i,(label,value) in enumerate([("A",12),("B",9)])],
      items=[dict(idx=0,text="Run B finished 3 ms sooner"),
             dict(kind="table",idx=1,pt=18,cells=[["Run","Time (ms)"],["A","12"],["B","9"]]),
             dict(kind="chart",idx=2,chart_type="COLUMN_CLUSTERED",categories=["A","B"],
                  series=[["Time",[12,9]]],unit="ms",axis_min=0,axis_max=14)]),
 dict(page=3,role="boundary",claim="One pair cannot establish repeatability",seconds=20,
      layout=str(t.slide_layouts[1].part.partname),must=["No replication"],
      notes="The limitation on p. 2 prevents estimating variability. Repeated trials would be needed.",
      evidence=[ref(2,"Limitations","No replication.",["No replication"])],
      items=[dict(idx=0,text="What remains uncertain?"),dict(idx=1,text="No replication\nVariation across runs is unknown.")])]
slides[1]["derived"]=[dict(op="difference",args=["12","9"],digits=0,suffix=" ms")]
plan=dict(count=3,seconds=60,slides=slides)
f=out/"plan.json"
save(f,plan)
deck=out/"work/presentation.pptx"
assert not build(out/"template.pptx",f,out/"work")["issues"]
assert not check(f,deck,out/"mapping.json")
assert not contains("19 ms","9 ms")
slides[1]["evidence"][1]["page"]=1
save(out/"wrong.json",plan)
assert any(x[1]=="quote" for x in check(out/"wrong.json",deck,out/"bad-page.json"))
p=Presentation(deck)
chart=next(s.chart for s in p.slides[1].shapes if s.has_chart)
d=CategoryChartData()
d.categories=["A","B"]
d.add_series("Time",[12,90])
chart.replace_data(d)
p.save(out/"wrong.pptx")
assert not compare(inspect(out/"wrong.pptx"),slides)
assert any(x[1]=="chart value" for x in check(f,out/"wrong.pptx",out/"bad-value.json"))
print("valid deck passed; wrong page and changed series detected")


p=Presentation(deck)
p.slides[1].shapes.title.text="Run B finished 4 ms sooner"
p.save(out/"wrong-difference.pptx")
assert any(x[1]=="derived mismatch" for x in check(f,out/"wrong-difference.pptx",out/"bad-difference.json"))
