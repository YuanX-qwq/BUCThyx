"""Dictionary-driven aggregate table audit. Python 3.10+, stdlib only."""
import csv, hashlib, json, platform, re, sys
from collections import Counter, defaultdict
from decimal import Decimal, Inexact, localcontext
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False,
                               sort_keys=True)+"\n", encoding="utf-8")


def number(s):
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", s):
        raise ValueError(s)
    x=Decimal(s)
    if abs(x.adjusted())>1000 or len(x.as_tuple().digits)>100:
        raise ValueError("outside supported precision")
    return x


def check(raw, cfg, index):
    row=raw.copy()
    events=[]
    def event(field, code, old, new, reason):
        events.append(dict(field=field,code=code,before=old,after=new,basis=reason))
    for field,val in raw.items():
        rule=cfg.get("normalize",{}).get(field,{})
        val2=val.strip() if rule.get("strip") else val
        val2=rule.get("aliases",{}).get(val2,val2)
        if rule.get("casefold"): val2=val2.casefold()
        if val2!=val:
            event(field,"normalize",val,val2,rule["basis"])
            row[field]=val2
    key=[row[k] for k in cfg["key"]]
    rec=dict(record=index,key=key,raw=raw,canonical=row,events=events,status="candidate")
    m,v,u=[cfg[k] for k in ("metric","value","unit")]
    rule=cfg["metrics"].get(row[m])
    def stop(code,field,reason):
        rec["status"]=code
        event(field,code,row[field],None,reason)
        return rec
    for k in cfg["key"]:
        if not row[k].strip() or row[k] in cfg.get("missing_keys",{}).get(k,[]):
            return stop("missing_key",k,cfg["basis"])
    if not rule: return stop("unknown_metric",m,cfg["basis"])
    basis=rule["basis"]
    s=row[v]
    if not s or s in rule.get("missing",{}):
        rec["missing_kind"]=rule.get("missing",{}).get(s,"blank")
        return stop("missing",v,basis)
    if re.match(r"^(?:[<>≤≥]|[Ll][Oo][Dd])",s):
        return stop("censored",v,basis)
    if row[u] not in rule["units"]: return stop("unknown_unit",u,basis)
    op=rule["units"][row[u]]
    if rule.get("decimal_comma") and "," in s and "." not in s:
        s=s.replace(",",".")
    try:
        x=number(s)
    except ValueError:
        return stop("invalid_number",v,basis)
    with localcontext() as ctx:
        ctx.prec=256
        ctx.traps[Inexact]=True
        value=x*number(str(op["scale"]))
        if "offset" in op: value+=number(str(op["offset"]))
    result=format(value,"f")
    rec["candidate_value"]=result
    if row[v]!=result or row[u]!=rule["target"]:
        event(v,"convert",row[v],result,basis)
    if row[u]!=rule["target"]:
        event(u,"unit",row[u],rule["target"],basis)
    row[v]=result
    row[u]=rule["target"]
    for bound,sign in [("min",-1),("max",1)]:
        if bound in rule:
            limit=number(str(rule[bound]))
            if (value<limit if sign<0 else value>limit) or (value==limit and rule.get(bound+"_exclusive")):
                return stop("out_of_range",v,basis)
    if rule.get("integer") and value!=value.to_integral_value():
        return stop("non_integer",v,basis)
    return rec


def clean(source,rules,out):
    source,rules,out=map(Path,(source,rules,out))
    cfg=json.loads(rules.read_text(encoding="utf-8-sig"),parse_float=str)
    if not cfg["key"] or cfg["metric"] not in cfg["key"]:
        raise ValueError("key must include metric")
    if out.exists() and any(out.iterdir()): raise ValueError("use a fresh output directory")
    hashes=[digest(source),digest(rules)]
    with source.open(encoding=cfg.get("encoding","utf-8-sig"),newline="",errors="strict") as f:
        reader=csv.DictReader(f,delimiter=cfg.get("delimiter",","),strict=True)
        fields=reader.fieldnames
        if not fields or len(set(fields))!=len(fields) or not all(fields):
            raise ValueError("missing or duplicate header")
        required=set(cfg["key"]+[cfg["metric"],cfg["unit"],cfg["value"]]+cfg.get("compare",[]))
        if required-set(fields): raise ValueError(sorted(required-set(fields)))
        records=[]
        for i,row in enumerate(reader,1):
            if None in row or None in row.values(): raise ValueError(("ragged row",i))
            rec=check(row,cfg,i)
            rec["line_end"]=reader.line_num
            records.append(rec)
    groups=defaultdict(list)
    for rec in records:
        if rec["status"]!="missing_key": groups[tuple(rec["key"])].append(rec)
    duplicate_groups=[]
    for key,group in groups.items():
        good=[r for r in group if r["status"]=="candidate"]
        if len(group)>1:
            duplicate_groups.append([r["record"] for r in group])
        def signature(rec):
            row=rec["canonical"]
            return (Decimal(row[cfg["value"]]),row[cfg["unit"]],
                    tuple(row[k] for k in cfg.get("compare",fields) if k!=cfg["value"]))
        conflict=len({signature(r) for r in good})>1
        for i,r in enumerate(good):
            if conflict: r["status"]="conflict"
            elif i:
                r["status"]="duplicate"
                r["duplicate_of"]=good[0]["record"]
            else: r["status"]="accepted"
            r["decision_basis"]=cfg["basis"]
    out.mkdir(parents=True,exist_ok=True)
    accepted=[r for r in records if r["status"]=="accepted"]
    with (out/"clean.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields)
        w.writeheader()
        w.writerows(r["canonical"] for r in accepted)
    with (out/"ledger.jsonl").open("w",encoding="utf-8") as f:
        for rec in records: f.write(json.dumps(rec,ensure_ascii=False)+"\n")
    saved=[json.loads(s) for s in (out/"ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    with (out/"clean.csv").open(encoding="utf-8",newline="") as f:
        actual=list(csv.DictReader(f))
    if (saved!=records or actual!=[r["canonical"] for r in accepted] or
        len({tuple(r[k] for k in cfg["key"]) for r in actual})!=len(actual)
        or hashes!=[digest(source),digest(rules)]):
        raise ValueError("reconciliation failed")
    field_counts={}
    for k in fields:
        counts=Counter(e["code"] for r in saved for e in r["events"] if e["field"]==k)
        missing=sum(1 for r in saved if any(e["field"]==k and e["code"] in ("missing","missing_key") for e in r["events"]))
        field_counts[k]=dict(events=dict(counts),raw_blank=sum(not r["raw"][k].strip() for r in saved),
             classified_missing=missing,classified_missing_rate=missing/len(saved) if saved else None,
             output_blank=sum(not r[k].strip() for r in actual))
    summary=dict(input_records=len(saved),output_records=len(actual),excluded=len(saved)-len(actual),
        status_counts=dict(Counter(r["status"] for r in saved)),repeated_key_groups=duplicate_groups,
        field_counts=field_counts,empty_input=not saved,python=platform.python_version(),
        sha256=dict(input=hashes[0],rules=hashes[1],script=digest(__file__),
                    clean=digest(out/"clean.csv"),ledger=digest(out/"ledger.jsonl")))
    write(out/"quality.json",summary)
    return summary

if __name__=="__main__":
    print(json.dumps(clean(*sys.argv[1:])["status_counts"]))

