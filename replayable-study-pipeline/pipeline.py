"""Staged reference implementation for a numeric outcome by category."""
import json,sys,sqlite3,platform,math,statistics,time,os
from pathlib import Path
from collections import Counter
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy
from source_check import audit,quote,sha
from analysis_core import describe,contrast,omnibus
from figure_qc import STYLE,interval,export


def require(ok,msg):
    if not ok: raise ValueError(msg)


def dump(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)


def write(file,obj):
    temp=file.with_suffix(".tmp")
    temp.write_text(dump(obj),encoding="utf-8")
    os.replace(temp,file)


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def ingest(c,base):
    path=base/c["database"]
    table=c["table"]
    source=audit(path,table,base/c["snapshot"]) if c.get("snapshot") else audit(path)
    if "comparison" in source:
        require(source["comparison"]["exact"],"snapshot differs; reconcile types, keys and versions")
    fields=[c[k] for k in ("id","group","value")]
    require(len(set(fields))==3 and set(fields)<={col[1] for col in source["tables"][table]["columns"]},"field mapping")
    sql="SELECT "+",".join(map(quote,fields))+" FROM "+quote(table)+" ORDER BY 1,2,3"
    con=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        rows=con.execute(sql).fetchall()
    finally: con.close()
    require(rows and len(rows)==source["tables"][table]["n"],"empty or inconsistent table")
    return dict(source=source,sql=sql,fields=fields,rows=rows)


def clean(raw,c):
    ledger=[]
    ids=Counter(r[0] for r in raw["rows"])
    for i,(key,g,v) in enumerate(raw["rows"],1):
        rec=dict(source_ordinal=i,id=key,group=g,raw=v)
        if key is None or not str(key).strip(): code="missing_id"
        elif ids[key]>1: code="repeated_id_review"
        elif g is None or not str(g).strip(): code="missing_group"
        elif str(g) not in c["order"]: code="unmapped_group"
        elif v is None or v in c.get("missing",[]) or not str(v).strip(): code="missing_value"
        else:
            try: value=float(v)*c.get("scale",1)+c.get("offset",0)
            except (ValueError,TypeError): code="invalid"
            else:
                if not math.isfinite(value): code="invalid"
                elif not c.get("min",-math.inf)<=value<=c.get("max",math.inf): code="outside_rule"
                else:
                    rec.update(value=value,group=str(g))
                    code="kept"
        rec["status"]=code
        ledger.append(rec)
    return dict(ledger=ledger,counts=dict(Counter(r["status"] for r in ledger)),basis=c["basis"])


def analyze(q,c):
    order=c["order"]
    require(len(order)==len(set(order)) and len(order)>=1,"bad group order")
    samples={g:[r["value"] for r in q["ledger"] if r["status"]=="kept" and r["group"]==g] for g in order}
    require(sum(map(len,samples.values()))==q["counts"].get("kept",0),"lost samples")
    require(all(len(v)>=2 for v in samples.values()),"need >=2 valid observations per group for SD")
    summary={g:describe(v) for g,v in samples.items()}
    for g,x in samples.items():
        np.testing.assert_allclose([summary[g]["mean"],summary[g]["sd"]],
                                   [statistics.mean(x),statistics.stdev(x)],atol=1e-12,rtol=1e-10)
    out=dict(summary=summary,unit=c["unit"],counts=q["counts"])
    if c["method"]=="welch":
        require(c.get("independence_basis") and len(order)>=2,"review design")
        out["inference"]=contrast(*samples.values()) if len(order)==2 else omnibus(samples)
    else: require(c["method"]=="descriptive","implement requested method explicitly")
    return out


def render(folder,r,c):
    names=c["order"]
    x=np.arange(len(names))
    y=np.array([r["summary"][g]["mean"] for g in names])
    sd=np.array([r["summary"][g]["sd"] for g in names])
    with mpl.rc_context(STYLE):
        fig,ax=plt.subplots(figsize=(max(4.2,1.1*len(names)),3.2),layout="constrained")
        obj=ax.errorbar(x,y,yerr=sd,fmt="o",color="#006BA4",capsize=5,lw=1.5)
        ax.set_xticks(x,[g+"\nn="+str(r["summary"][g]["n"]) for g in names])
        ax.set_ylabel(c["value"]+" ("+r["unit"]+")")
        ax.set_title("Mean and sample SD",loc="left",weight="bold",pad=10)
        ax.grid(axis="y",lw=.6,color="#DBE3E9")
        ax.set_axisbelow(True)
        ax.margins(x=.25,y=.18)
        check=interval(obj,x,y,y-sd,y+sd)
        cap=c["value"]+" ("+r["unit"]+") by "+c["group"]+". Points show means; bars show ±1 sample SD. "+", ".join(g+" n="+str(r["summary"][g]["n"]) for g in names)+"."
        info=export(fig,folder,"figure",cap,[check],formats=("png",))
        plt.close(fig)
        require(not info["warnings"],"review render warnings: "+str(info["warnings"]))
    return dict(figure="figure.png",caption=cap,checks=info["checks"])


def report(r,fig,c):
    lines=["# "+c["value"],"",fig["caption"],"","![Group comparison](figure.png)","",
           "|Group|n|Mean|SD|Median|","|---|---:|---:|---:|---:|"]
    for g in c["order"]:
        s=r["summary"][g]
        lines.append(f'|{g}|{s["n"]}|{s["mean"]:.6g}|{s["sd"]:.6g}|{s["median"]:.6g}|')
    lines.extend(["","Disposition: "+json.dumps(r["counts"],ensure_ascii=False),c["basis"]])
    if "inference" in r:
        z=r["inference"]
        lines.extend(["",c["independence_basis"]])
        if "t" in z:
            lines.append(f'{c["order"][0]} minus {c["order"][1]} = {z["first_minus_second"]:.6g} {r["unit"]}, 95% CI [{z["ci"][0]:.6g}, {z["ci"][1]:.6g}], Welch t({z["df"]:.6g})={z["t"]:.6g}, two-sided p={z["p"]:.6g}.')
        else:
            lines.append(f'Welch F({z["df1"]}, {z["df2"]:.6g})={z["F"]:.6g}, p={z["p"]:.6g}. See analysis.json for pairwise Holm adjustments.')
    return "\n".join(lines)+"\n"


def run(plan,folder):
    plan,folder=Path(plan),Path(folder)
    c=read(plan)
    base=plan.parent
    inputs=[plan,base/c["database"]]+([base/c["snapshot"]] if c.get("snapshot") else [])
    scripts=[Path(__file__).with_name(k+".py") for k in ["pipeline","source_check","analysis_core","figure_qc"]]
    def fingerprint():
        return dict(inputs=[sha(p) for p in inputs],scripts={p.name:sha(p) for p in scripts},
            python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,
            matplotlib=mpl.__version__,sqlite=sqlite3.sqlite_version)
    key=fingerprint()
    folder.mkdir(parents=True,exist_ok=True)
    log=folder/"checkpoints.json"
    if log.exists():
        meta=read(log)
        require(meta["key"]==key,"inputs, code or environment changed: use a fresh version directory")
    else:
        require(not any(folder.iterdir()),"choose an empty directory")
        meta=dict(key=key,stages=[])
    steps=[("raw.json",lambda:ingest(c,base)),("clean.json",lambda:clean(read(folder/"raw.json"),c)),
           ("analysis.json",lambda:analyze(read(folder/"clean.json"),c)),
           ("plot.json",lambda:render(folder,read(folder/"analysis.json"),c)),
           ("report.md",lambda:report(read(folder/"analysis.json"),read(folder/"plot.json"),c))]
    for i,(name,fn) in enumerate(steps):
        if i<len(meta["stages"]):
            old=meta["stages"][i]
            if old["name"]==name and old["files"] and all((folder/f).is_file() and sha(folder/f)==h for f,h in old["files"].items()):
                continue
        meta["stages"]=meta["stages"][:i]
        meta["state"]="running"
        meta.pop("error",None)
        write(log,meta)
        start=time.perf_counter()
        try:
            result=fn()
            if name.endswith(".json"): write(folder/name,result)
            else: (folder/name).write_text(result,encoding="utf-8")
            files=[name]+(["figure.png","figure.txt","figure.json"] if i==3 else [])
            require(fingerprint()==key,"input drift")
            meta["stages"].append(dict(name=name,files={k:sha(folder/k) for k in files},
                                       seconds=time.perf_counter()-start))
            write(log,meta)
        except Exception as e:
            meta.update(state="failed",error=dict(step=name,message=str(e)))
            write(log,meta)
            raise
    meta["state"]="complete"
    write(log,meta)
    return meta


if __name__=="__main__":
    print(run(*sys.argv[1:])["state"])

