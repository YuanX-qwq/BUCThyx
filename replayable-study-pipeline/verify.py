"""Independent readback for the bundled reference grouped analysis."""
import json,math,statistics,sys
from pathlib import Path
from collections import Counter
from source_check import sha


def check(ok,why):
    if not ok: raise ValueError(why)


def verify(plan,folder):
    folder=Path(folder)
    def load(x): return json.loads(Path(x).read_text(encoding="utf-8"))
    c=load(plan)
    meta=load(folder/"checkpoints.json")
    check(meta["state"]=="complete" and len(meta["stages"])==5,"not a completed run")
    files=[Path(plan),Path(plan).parent/c["database"]]
    if c.get("snapshot"): files.append(Path(plan).parent/c["snapshot"])
    check(meta["key"]["inputs"]==[sha(p) for p in files],"source version")
    for stage in meta["stages"]:
        for name,h in stage["files"].items(): check(sha(folder/name)==h,name)
    raw=load(folder/"raw.json")["rows"]
    q=load(folder/"clean.json")
    r=load(folder/"analysis.json")
    fig=load(folder/"plot.json")
    report=(folder/"report.md").read_text(encoding="utf-8")
    check(len(raw)==len(q["ledger"])==sum(r["counts"].values()),"row count")
    check(Counter(t["status"] for t in q["ledger"])==q["counts"]==r["counts"],"dispositions")
    check(fig["caption"] in report and fig["caption"]==(folder/"figure.txt").read_text(encoding="utf-8").strip(),"caption")
    means=[]
    for i,g in enumerate(c["order"]):
        vals=[]
        for t in q["ledger"]:
            if t["status"]!="kept" or t["group"]!=g: continue
            k,label,val=raw[t["source_ordinal"]-1]
            check(t["id"]==k and str(label)==g and val==t["raw"],"row lineage")
            vals.append(float(val)*c.get("scale",1)+c.get("offset",0))
        n=len(vals)
        mean=statistics.mean(vals)
        sd=statistics.stdev(vals)
        med=statistics.median(vals)
        means.append(mean)
        s=r["summary"][g]
        check(s["n"]==n and all(math.isclose(s[k],v,abs_tol=1e-12) for k,v in
              [("mean",mean),("sd",sd),("median",med)]),"summary")
        for key,v in [("lower",mean-sd),("upper",mean+sd)]:
            check(math.isclose(fig["checks"][0][key][i],v,abs_tol=1e-12),"whisker")
        check(f"|{g}|{n}|{s['mean']:.6g}|{s['sd']:.6g}|{s['median']:.6g}|" in report,"table")
    if len(means)==2 and c["method"]=="welch":
        check(math.isclose(means[0]-means[1],r["inference"]["first_minus_second"],abs_tol=1e-12),"direction")
    print("verified",len(raw),"rows and",len(means),"groups")

if __name__=="__main__": verify(*sys.argv[1:])

