"""Read-only SQLite inventory and optional exact CSV reconciliation."""
import csv, hashlib, json, sqlite3, sys
from collections import Counter
from pathlib import Path


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def quote(name):
    return '"'+name.replace('"','""')+'"'


def audit(database,table=None,snapshot=None):
    path=Path(database).resolve()
    out=dict(sha256=sha(path),sqlite=sqlite3.sqlite_version,tables={},sql=[])
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("BEGIN")
    def query(sql):
        out["sql"].append(sql)
        return db.execute(sql).fetchall()
    try:
        out["quick_check"]=query("PRAGMA quick_check")
        if out["quick_check"]!=[("ok",)]: raise ValueError("database integrity")
        for name,ddl in query("SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name"):
            if name.startswith("sqlite_") or (ddl or "").upper().startswith("CREATE VIRTUAL"): continue
            t=quote(name)
            cols=query("PRAGMA table_info("+t+")")
            count=query("SELECT COUNT(*) FROM "+t)[0][0]
            out["tables"][name]=dict(ddl=ddl,columns=cols,n=count,
                nulls={c[1]:count-query("SELECT COUNT("+quote(c[1])+") FROM "+t)[0][0] for c in cols})
        if table is not None:
            if table not in out["tables"]: raise ValueError("unknown table")
            with open(snapshot,encoding="utf-8-sig",newline="") as f:
                reader=csv.reader(f,strict=True)
                fields=next(reader)
                if not fields or len(fields)!=len(set(fields)) or set(fields)-{c[1] for c in out["tables"][table]["columns"]}:
                    raise ValueError("review field mapping")
                a=Counter()
                for row in reader:
                    if len(row)!=len(fields): raise ValueError("ragged snapshot")
                    a[tuple(row)]+=1
            rows=query("SELECT "+",".join(map(quote,fields))+" FROM "+quote(table))
            b=Counter(tuple(None if x is None else str(x) for x in row) for row in rows)
            out["comparison"]=dict(snapshot_sha256=sha(snapshot),columns=fields,
                    snapshot_rows=sum(a.values()),sql_rows=sum(b.values()),exact=a==b,
                    snapshot_only=sum((a-b).values()),sql_only=sum((b-a).values()))
    finally:
        db.close()
    if sha(path)!=out["sha256"]: raise ValueError("source changed")
    return out

if __name__=="__main__":
    print(json.dumps(audit(*sys.argv[1:]),ensure_ascii=False,indent=2))

