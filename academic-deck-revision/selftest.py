"""Synthetic fixtures only. Run in a new directory."""
import json,sys
from pathlib import Path
from audit import changes
from adapt import build,Presentation,inspect,compare
from pptx.util import Inches
from pptx.chart.data import CategoryChartData

root=Path(sys.argv[1])
root.mkdir(parents=True,exist_ok=False)
t=Presentation()

t.save(root/"template.pptx")
source=Presentation()
source.slide_width=Inches(13.333)
a=source.slides.add_slide(source.slide_layouts[1])
a.shapes.title.text="Synthetic timing study"
a.placeholders[1].text="Two simulated runs"
b=source.slides.add_slide(source.slide_layouts[1])
b.shapes.title.text="Run B took 3 ms less"
table=b.shapes.add_table(3,2,Inches(1),Inches(2),Inches(4),Inches(2))
for i,row in enumerate([["Run","Time (ms)"],["A","12"],["B","9"]]):
    for j,v in enumerate(row): table.table.cell(i,j).text=v
source.save(root/"start.pptx")
slides=[
 dict(page=1,seconds=10,layout=str(t.slide_layouts[0].part.partname),
      evidence="Synthetic heading",notes="Compare two individual observations.",must=["Synthetic timing study"],
      items=[dict(idx=0,**{"from":[1,a.shapes.title.shape_id]}),dict(idx=1,**{"from":[1,a.placeholders[1].shape_id]})]),
 dict(page=2,seconds=30,layout=str(t.slide_layouts[3].part.partname),
      evidence="Synthetic table, rows A and B",notes="Read A then B. These runs do not establish a general effect.",
      must=["12","9","Time (ms)"],items=[dict(idx=0,**{"from":[2,b.shapes.title.shape_id]}),
      dict(kind="table",idx=1,pt=18,**{"from":[2,table.shape_id]}),
      dict(kind="chart",idx=2,chart_type="COLUMN_CLUSTERED",axis_min=0,axis_max=14,categories=["A","B"],series=[["Time",[12,9]]],unit="ms")])]
plan=dict(count=2,seconds=40,slides=slides)
def execute(name):
    path=root/("plan.json" if name=="work" else "invalid.json")
    path.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    return build(root/"template.pptx",path,root/name,root/"start.pptx")
report=execute("work")
assert not report["issues"]
p=Presentation(root/"work/presentation.pptx")
chart_id=next(s.shape_id for s in p.slides[1].shapes if s.has_chart)
chart=next(s.chart for s in p.slides[1].shapes if s.has_chart)
data=CategoryChartData()
data.categories=["A","B"]
data.add_series("Time",[12,90])
chart.replace_data(data)
p.save(root/"changed.pptx")
assert compare(inspect(root/"changed.pptx"),slides)==[]
from proof import proof
assert proof(root/"template.pptx",root/"plan.json",root/"work/presentation.pptx")["issues"]==[]
assert [2,"series drift"] in proof(root/"template.pptx",root/"plan.json",root/"changed.pptx")["issues"]
print("old checks missed chart corruption, new checks caught it")
plan["seconds"]=41
try: execute("wrong")
except ValueError as e: assert str(e)=="timing"
else: raise AssertionError("timing not checked")
plan["seconds"]=40
print("roundtrip and timing passed")




from edit import edit,changed_keys,series
base=root/"work/presentation.pptx"
assert changes(inspect(base),inspect(root/"changed.pptx"))==[]
assert changed_keys(base,root/"changed.pptx")=={(2,chart_id)}
source=Presentation(base)
s=source.slides[1]
title=s.shapes.title
table=next(a for a in s.shapes if a.has_table)
chart=next(a for a in s.shapes if a.has_chart)
old=series(chart.chart)
new=dict(categories=["A","B"],series=[["Time",[12,10]]])
pages=plan["slides"]
page=pages[1]
page["must"]=["12","10","Time (ms)","2 ms less"]
page["items"][2].update(new)
page["notes"]="Two simulated readings. B was 2 ms faster. Do not generalize from one pair."
page["notes_reason"]="Revised synthetic run B"
page["edits"]=[dict(id=title.shape_id,old="3 ms",new="2 ms"),
               dict(id=table.shape_id,cell=[2,1],old="9",new="10"),
               dict(id=chart.shape_id,kind="chart",old=old,new=new)]
for op in page["edits"]:
    op.update(reason="Update derived comparison and its source values",source="Synthetic revision B, row 2")
def save():
    (root/"edit.json").write_text(json.dumps(plan,indent=2),encoding="utf-8")
save()
log=edit(base,root/"edit.json",root/"revised")
assert not log["issues"] and not log["pages"][0]["changed"] and len(log["pages"][1]["changed"])==4
assert not proof(root/"template.pptx",root/"edit.json",root/"revised/presentation.pptx")["issues"]
page["edits"][0]["old"]="99 ms"
(root/"bad.json").write_text(json.dumps(plan),encoding="utf-8")
try: edit(base,root/"bad.json",root/"bad")
except ValueError: pass
else: raise AssertionError("stale edit accepted")
print("chart-only regression detected, protected page preserved, stale edit rejected")


