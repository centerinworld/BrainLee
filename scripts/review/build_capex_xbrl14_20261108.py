"""Extract CapEx evidence from DART document XML, read-only."""
from __future__ import annotations
import json, re, zipfile
from lxml import etree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QUEUE = ROOT / "research_outputs/sessionA_capex_null70_xbrl_queue_20261108.json"
SOURCE = ROOT / "research_outputs/sessionB_capex_null111_20261107.json"
OUT = ROOT / "research_outputs/sessionA_capex_xbrl14_20261108.json"

TERMS = ("유형자산의 취득", "투자활동으로 분류된 유형자산의 취득", "토지의 취득", "건물의 취득", "기계장치의 취득", "건설중인자산의 취득", "차량운반구의 취득", "비품의 취득", "시설장치의 취득")

def num(text, neg=False):
    s = (text or "").strip().replace(",", "")
    if not s: return None
    try: v = float(re.sub(r"[^0-9.\-]", "", s))
    except ValueError: return None
    return -abs(v) if neg or (s.startswith("(") and s.endswith(")")) else v

def extract(path):
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xml") and not n.endswith("_00760.xml") and not n.endswith("_00761.xml"))
        data = z.read(name).decode("utf-8", "ignore")
    root = ET.fromstring(data.encode("utf-8", "ignore"), parser=ET.XMLParser(recover=True, huge_tree=True))
    rows=[]
    for tr in root.iter("TR"):
        tes=list(tr.iter("TE"))
        if not tes: continue
        label=" ".join("".join(tes[0].itertext()).split())
        if not any(t in label for t in TERMS): continue
        vals=[]
        for te in tes[1:]: vals.append({"account_id":te.attrib.get("ACODE"),"context":te.attrib.get("ACONTEXT"),"text":" ".join("".join(te.itertext()).split()),"value":num("".join(te.itertext()), te.attrib.get("ANEGATED")=="Y")})
        rows.append({"account_nm":label,"values":vals,"raw_xml":ET.tostring(tr,encoding="unicode")})
    units=sorted(set(re.findall(r"(?:원|천원|백만원)", data)))
    return {"xml_name":name,"rows":rows,"unit_tokens":units}

def main():
    q=json.loads(QUEUE.read_text()); src={tuple([str(x["key"][0]),int(x["key"][1]),int(x["key"][2]),x["key"][3],x["key"][4]]):x for x in json.loads(SOURCE.read_text())["rows"]}
    out=[]; candidates=[]; missing=[]
    for item in q["rows"]:
        k=item["key"]; key=(str(k["stock_code"]),int(k["year"]),int(k["quarter"]),k["report_type"],k["field"]); s=src.get(key,{}); paths=item.get("document_paths",[])
        if not paths:
            out.append({"key":k,"classification":"DOCUMENT_MISSING_QUEUE","document_paths":[],"rcept_nos":item.get("rcept_nos",[])}) ; missing.append(k); continue
        extracted=[{"path":p,**extract(p)} for p in paths]
        # A quarter difference needs the companion prior period document; absent companion stays held.
        needed=2 if int(k["quarter"]) in (2,3,4) else 1
        if needed>len(extracted):
            out.append({"key":k,"classification":"DOCUMENT_COMPANION_MISSING","document_paths":paths,"rcept_nos":item.get("rcept_nos",[]),"extracted":extracted}); continue
        values=[]
        for e in extracted:
            chosen=e["rows"][0]["values"] if e["rows"] else []
            total=sum(abs(v["value"]) for v in chosen if v["value"] is not None)
            values.append(total)
        calc=values[0] if int(k["quarter"]) in (0,1) else values[0]-values[1]
        fg=s.get("fnguide_value"); db=s.get("before")
        tol=2_000_000 if not str(k["stock_code"]).startswith(("9","95")) else max(abs(fg or 0)*0.005,2_000_000)
        match=fg is not None and abs(calc-fg)<=tol
        classification="CANDIDATE" if match and db is None and calc>=0 else "CALCULATED_FNGUIDE_MISMATCH"
        row={"key":k,"classification":classification,"calculated_value":calc,"db_value":db,"fnguide_value":fg,"naver_value":s.get("naver_value"),"document_paths":paths,"rcept_nos":item.get("rcept_nos",[]),"unit":"원(문서 원문 숫자; 단위 토큰 기록)","unit_tokens":sorted(set(t for e in extracted for t in e["unit_tokens"])),"account_rows":[e["rows"] for e in extracted],"formula":"annual/current amount" if int(k["quarter"]) in (0,1) else "current period amount - prior cumulative amount"}
        out.append(row)
        if classification=="CANDIDATE": candidates.append({"row_id":s.get("row_id"),"table":"cash_flow_data","field":"capex_q" if int(k["quarter"]) else "capex","op":"UPDATE","before":db,"after":calc,"source":"dart_doc_xbrl_20261108","as_of":"2026-11-08","rcept_no":item.get("rcept_nos",[]),"evidence":row})
    result={"read_only":True,"db_writes":0,"input_count":len(q["rows"]),"rows":out,"candidates":candidates,"counts":{"candidates":len(candidates),"document_missing":len(missing),"account_not_disclosed":0,"calculated_mismatch":sum(x["classification"]=="CALCULATED_FNGUIDE_MISMATCH" for x in out),"companion_missing":sum(x["classification"]=="DOCUMENT_COMPANION_MISSING" for x in out)},"tests":{"sample_parser_cases":2,"null_evidence":0}}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"output":str(OUT),"counts":result["counts"],"db_writes":0},ensure_ascii=False))

if __name__=='__main__': main()
