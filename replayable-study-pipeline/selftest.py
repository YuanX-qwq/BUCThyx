"""All rows and field definitions below are synthetic."""
import sqlite3,sys,json
from pathlib import Path
from pipeline import run,read,write,require,sha

p=Path(sys.argv[1])
p.mkdir(parents=True,exist_ok=False)
db=sqlite3.connect(p/"test.db")
db.execute("create table sample(id text, arm text, signal real)")
db.executemany("insert into sample values(?,?,?)",[
 ("01","A",1),("02","A",2),("03","A",3),("04","B",3),("05","B",4),("06","B",5),
 ("07","A",None),("08","B",81),("09","B",4),("09","B",5)])
db.commit()
plan=p/"plan.json"
write(plan,dict(database="test.db",table="sample",id="id",group="arm",value="signal",
    unit="mV",order=["A","B"],min=0,max=10,basis="Synthetic rule: unique IDs, valid range 0 to 10 mV; isolate repeated IDs.",
    method="welch",independence_basis="Independent units assumed only for this synthetic demonstration."))
a=p/"v1"
from verify import verify
meta=run(plan,a)
verify(plan,a)
r=read(a/"analysis.json")
require(r["counts"]==dict(kept=6,missing_value=1,outside_rule=1,repeated_id_review=2),"disposition")
require(r["inference"]["first_minus_second"]==-2 and r["inference"]["df"]==4,"estimate")
require("|A|3|2|1|2|" in (a/"report.md").read_text(),"report")
require(read(a/"plot.json")["checks"][0]["lower"]==[1,3],"whiskers")
require(run(plan,a)==meta,"unchanged replay")
original=sha(a/"analysis.json")
(a/"analysis.json").write_text("{}")
(a/"report.md").write_text("stale")
try: verify(plan,a)
except ValueError: pass
else: raise AssertionError('corruption missed')
fixed=run(plan,a)
verify(plan,a)
require(fixed["stages"][:2]==meta["stages"][:2] and sha(a/"analysis.json")==original,"recovery")
require("stale" not in (a/"report.md").read_text(),"stale report")
db.execute("update sample set signal=4 where id='01'")
db.commit()
try: run(plan,a)
except ValueError as e: require("fresh version" in str(e),"wrong rejection")
else: raise AssertionError("stale result reused")
b=p/"v2"
run(plan,b)
verify(plan,b)
require("|A|3|3|1|3|" in (b/"report.md").read_text(),"report failed to refresh")
require(sha(a/"figure.png")!=sha(b/"figure.png"),"stale figure")
db.execute("delete from sample where arm='B'")
db.commit()
db.close()
try: run(plan,p/"short")
except ValueError:
    checkpoint=read(p/"short/checkpoints.json")
    require(checkpoint["error"]["step"]=="analysis.json" and len(checkpoint["stages"])==2,"failure checkpoint")
else: raise AssertionError("missing group not detected")
print("five stages, recovery, update and failure record verified")


