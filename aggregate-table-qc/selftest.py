"""Synthetic fixtures only. Run python -B selftest.py."""
import csv,json,tempfile
from pathlib import Path
from clean import clean,digest

def run():
    rules=Path(__file__).with_name("example.json")
    header="sample,metric,value,unit\n"
    rows=""" 01A,C,1.50,mg/L
01a,C,1500,μg/L
02,C,0,mg/L
03,C,ND,mg/L
04,C,-999,mg/L
05,C,<0.1,mg/L
06,C,21,mg/L
07,C,2,mg/L
07,C,3,mg/L
08,C,2e4,µg/L
09,C,8,ppm
10,C,NaN,mg/L
,C,4,mg/L
12,X,3,mg/L
13,C, ,mg/L
"""
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        source=p/"raw.csv"
        source.write_text(header+rows,encoding="utf-8-sig")
        orig=digest(source)
        a=clean(source,rules,p/"a")
        b=clean(source,rules,p/"b")
        assert a==b and orig==digest(source)
        for file in ("quality.json","clean.csv","ledger.jsonl"):
            assert digest(p/"a"/file)==digest(p/"b"/file)
        with (p/"a/clean.csv").open(encoding="utf-8") as f:
            assert list(csv.reader(f))[1:]==[["01a","C","1.50","mg/L"],["02","C","0","mg/L"],["08","C","20","mg/L"]]
        ledger=[json.loads(s) for s in (p/"a/ledger.jsonl").read_text(encoding="utf-8").splitlines()]
        expected="accepted duplicate accepted missing missing censored out_of_range conflict conflict accepted unknown_unit invalid_number missing_key unknown_metric missing"
        assert " ".join(r["status"] for r in ledger)==expected
        assert ledger[1]["duplicate_of"]==1 and ledger[3]["missing_kind"]=="not_detected"
        assert a["repeated_key_groups"]==[[1,2],[8,9]]
        assert a["field_counts"]["value"]["classified_missing_rate"]==3/15
        assert sum(a["status_counts"].values())==15 and a["excluded"]==12
        print(a["status_counts"])
        from verify import verify
        verify(source,rules,p/"a")
        a["excluded"]=11
        (p/"a/quality.json").write_text(json.dumps(a),encoding="utf-8")
        try: verify(source,rules,p/"a")
        except ValueError as e: print("report drift detected:",e)
        else: raise AssertionError("drift missed")
        (p/"b/clean.csv").write_text("changed",encoding="utf-8")
        try: verify(source,rules,p/"b")
        except ValueError as e: print("file drift detected:",e)
        else: raise AssertionError("drift missed")
        source.write_text(header,encoding="utf-8")
        assert clean(source,rules,p/"empty")["empty_input"]
        source.write_text(header+"01,C,,mg/L\n",encoding="utf-8")
        assert clean(source,rules,p/"missing")["output_records"]==0
        for i,bad in enumerate([b"\xff\xfe",b"x,x\n",header.encode()+b"a,C,1\n"]):
            source.write_bytes(bad)
            try: clean(source,rules,p/str(i))
            except (ValueError,UnicodeError): pass
            else: raise AssertionError("bad input accepted")
        print("all checks passed")

if __name__=="__main__": run()


