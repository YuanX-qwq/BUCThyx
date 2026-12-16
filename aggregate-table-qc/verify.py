"""Check the internal CSV bundle against the input independently of clean.py."""
import csv,hashlib,json,sys
from collections import Counter,defaultdict
from pathlib import Path


def require(ok,what):
    if not ok: raise ValueError(what)


def verify(source,rules,out):
    src,r,d=map(Path,(source,rules,out))
    cfg=json.loads(r.read_text(encoding="utf-8-sig"))
    qa=json.loads((d/"quality.json").read_text(encoding="utf-8"))
    for name,path in {"input":src,"rules":r,"clean":d/"clean.csv","ledger":d/"ledger.jsonl",
                      "script":Path(__file__).with_name("clean.py")}.items():
        require(hashlib.sha256(path.read_bytes()).hexdigest()==qa["sha256"][name],name+" hash")
    with src.open(encoding=cfg.get("encoding","utf-8-sig"),newline="") as f:
        original=list(csv.DictReader(f,delimiter=cfg.get("delimiter",",")))
    with (d/"clean.csv").open(encoding="utf-8",newline="") as f:
        actual=list(csv.DictReader(f))
    rows=[json.loads(line) for line in (d/"ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    require([x["raw"] for x in rows]==original,"snapshot")
    statuses=Counter(x["status"] for x in rows)
    require(dict(statuses)==qa["status_counts"] and "candidate" not in statuses,"statuses")
    require(len(rows)==qa["input_records"]==qa["output_records"]+qa["excluded"],"counts")
    require(len(actual)==qa["output_records"]==statuses["accepted"],"accepted")
    accepted={}
    conflicts=set()
    groups=defaultdict(list)
    for i,row in enumerate(rows,1):
        x=row["raw"].copy()
        require(row["record"]==i,"source order")
        for ev in row["events"]:
            k=ev["field"]
            require(x[k]==ev["before"] and ev["basis"],"broken event chain")
            if ev["code"] in ("normalize","convert","unit"): x[k]=ev["after"]
        require(x==row["canonical"],"unlogged mutation")
        key=tuple(x[k] for k in cfg["key"])
        require(list(key)==row["key"],"key drift")
        if row["status"]!="missing_key": groups[key].append(i)
        if row["status"]=="conflict": conflicts.add(key)
        if row["status"]=="accepted":
            require(key not in accepted,"nonunique")
            accepted[key]=row
        if row["status"]=="duplicate":
            require(key in accepted and accepted[key]["record"]==row["duplicate_of"],"orphan duplicate")
    require(not conflicts.intersection(accepted),"leaked conflict")
    require([ids for ids in groups.values() if len(ids)>1]==qa["repeated_key_groups"],"groups")
    require([r["canonical"] for r in accepted.values()]==actual,"output mismatch")
    for k,q in qa["field_counts"].items():
        tally=Counter(e["code"] for r in rows for e in r["events"] if e["field"]==k)
        require(dict(tally)==q["events"],"events "+k)
        n=tally["missing"]+tally["missing_key"]
        require(n==q["classified_missing"] and q["classified_missing_rate"]==(n/len(rows) if rows else None),"missing "+k)
        require(sum(not a[k].strip() for a in actual)==q["output_blank"],"blank "+k)
        require(sum(not a[k].strip() for a in original)==q["raw_blank"],"source blank "+k)
    print("verified",len(rows),"records,",len(actual),"accepted")

if __name__=="__main__": verify(*sys.argv[1:])

