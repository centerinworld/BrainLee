#!/usr/bin/env python3
"""읽기 전용 XBRL D&A/CapEx 표본 검증기.

순수 파서(parse_xbrl)를 별도 모듈로 유지해 fin_norm 편입을 쉽게 한다.
DB에는 쓰지 않으며, 표본 산출물만 생성한다.
"""
from __future__ import annotations
import argparse, glob, json, zipfile, random, collections, sys
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"xbrli":"http://www.xbrl.org/2003/instance", "xbrldi":"http://xbrl.org/2006/xbrldi"}
TAGS = {
    "ppe_dep": {"DepreciationPropertyPlantAndEquipment"},
    "rou_dep": {"DepreciationRightofuseAssets"},
    "intangible_amort": {"AmortisationIntangibleAssetsOtherThanGoodwill", "AmortisationExpense"},
    "invest_property_dep": {"DepreciationInvestmentProperty"},
    "da_total": {"DepreciationAndAmortisationExpense"},
    "adj_dep": {"AdjustmentsForDepreciationExpense"},
    "adj_amort": {"AdjustmentsForAmortisationExpense"},
    "capex_ppe": {"PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "PurchaseOfPropertyPlantAndEquipment"},
    "capex_intangible": {"PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities", "PurchaseOfIntangibleAssets"},
    "capex_rou": {"PurchaseOfRightofuseAssets"},
}
REV = {v:k for k,vs in TAGS.items() for v in vs}

def _key_for_tag(tag):
    if tag in REV: return REV[tag]
    low=tag.lower().replace('_','')
    # DART/entity 확장 태그: 이름 패턴을 명시적으로 허용한다.
    pats=(('purchaseofpropertyplantandequipment','capex_ppe'),('purchaseofintangibleassets','capex_intangible'),('purchaseofrightofuseassets','capex_rou'),('depreciationpropertyplantandequipment','ppe_dep'),('depreciationrightofuseassets','rou_dep'),('amortisationintangibleassets','intangible_amort'),('amortizationintangibleassets','intangible_amort'),('depreciationandinamortisationexpense','da_total'),('depreciationandamortizationexpense','da_total'),('adjustmentsfordepreciation','adj_dep'),('adjustmentsforamortisation','adj_amort'),('adjustmentsforamortization','adj_amort'),('depreciationinvestmentproperty','invest_property_dep'))
    for p,k in pats:
        if p in low: return k
    return None

def _fs(members):
    s = " ".join(members).lower()
    if "separate" in s: return "OFS"
    if not members or "consolidated" in s: return "CFS"
    return None

def _period(ctx):
    p = ctx.find("xbrli:period", NS)
    if p is None: return None
    i = p.findtext("xbrli:instant", namespaces=NS)
    if i: return (i, i, 0)
    s = p.findtext("xbrli:startDate", namespaces=NS); e = p.findtext("xbrli:endDate", namespaces=NS)
    if not s or not e: return None
    try: days = (date.fromisoformat(e)-date.fromisoformat(s)).days
    except ValueError: return None
    return (s,e,days)

def parse_xbrl(blob: bytes, year: int, quarter: int|None=None) -> dict:
    """Return {CFS/OFS: {tag: [{value,start,end,days,unit,decimals}]}}."""
    root=ET.fromstring(blob); contexts={}
    for c in root.findall("xbrli:context", NS):
        per=_period(c)
        if per: contexts[c.get("id")]=(per, [m.text or "" for m in c.findall(".//xbrldi:explicitMember",NS)])
    out={"CFS":{},"OFS":{}}
    for el in root.iter():
        tag=el.tag.rsplit("}",1)[-1]; key=_key_for_tag(tag)
        if not key or not el.text or el.get("contextRef") not in contexts: continue
        (s,e,days),members=contexts[el.get("contextRef")]; fs=_fs(members)
        if not fs or not e.startswith(str(year)): continue
        # q=0 annual duration; q1/2/3 duration is retained and selected by caller.
        try: val=abs(float(el.text)); dec=el.get("decimals"); dec=float(dec) if dec not in (None,"INF") else None
        except ValueError: continue
        out[fs].setdefault(key,[]).append({"value":val,"start":s,"end":e,"days":days,"unit":el.get("unitRef"),"decimals":dec,"tag":tag})
    return {k:v for k,v in out.items() if v}

def zip_blob(path):
    with zipfile.ZipFile(path) as z:
        names=[n for n in z.namelist() if n.lower().endswith(".xbrl")]
        if not names: return None
        return z.read(names[0])

def diagnose_empty(blob: bytes, year: int, quarter: int, fs: str) -> dict:
    """관련 태그를 모두 보존하는 읽기 전용 진단 함수."""
    root=ET.fromstring(blob); contexts={}
    for c in root.findall("xbrli:context", NS):
        per=_period(c); members=[m.text or "" for m in c.findall(".//xbrldi:explicitMember",NS)]
        if per: contexts[c.get("id")]={"period":per,"members":members,"fs":_fs(members)}
    hits=[]
    for el in root.iter():
        tag=el.tag.rsplit("}",1)[-1]; low=tag.lower()
        if not any(x in low for x in ("depreciation","amortisation","amortization","감가상각","상각")): continue
        ctx=contexts.get(el.get("contextRef"),{})
        hits.append({"tag":tag,"namespace":el.tag.split('}')[0].lstrip('{') if '}' in el.tag else '',"contextRef":el.get("contextRef"),"period":ctx.get("period"),"members":ctx.get("members"),"fs":ctx.get("fs"),"value":el.text,"unit":el.get("unitRef"),"decimals":el.get("decimals")})
    matching=[h for h in hits if h.get('fs')==fs]
    if not matching: reason='b_dimension_mismatch' if hits else 'e_instance_absent'
    elif not any(h.get('period') and (h['period'][2]>=330 if quarter==0 else h['period'][2]<330) for h in matching): reason='c_period_context_mismatch'
    elif any(h['namespace'].lower().startswith(('http://dart','http://www.dart')) or h['tag'].lower().startswith(('dart_','entity')) for h in matching): reason='a_extension_tag'
    else: reason='d_file_or_tag_selection'
    return {"reason":reason,"all_hits":hits,"matching_hits":matching}

def find_zip(raw, code, year, quarter):
    pat=f"{code}_{year}_*.zip" if quarter==0 else f"{code}_{year}Q{quarter}_*.zip"
    return sorted(glob.glob(str(raw/pat)))

def choose(cells, field, fs, year, quarter):
    # duration matching: annual>=330 days; Q1<=110, Q2 150-210, Q3 240-300.
    vals=cells.get(fs,{}).get(field,[])
    target={1:(60,120),2:(150,220),3:(240,310)}.get(quarter,(330,430))
    hit=[x for x in vals if target[0] <= x["days"] <= target[1]]
    return hit[-1]["value"] if hit else None

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--sample"); ap.add_argument("--raw",default="/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_xbrl"); ap.add_argument("--out",required=True); ap.add_argument("--random-field-sample",action="store_true"); ap.add_argument("--diagnose-empty",action="store_true"); ap.add_argument("--seed",type=int,default=20261029); a=ap.parse_args()
    if a.diagnose_empty:
        d=json.loads(Path(a.sample).read_text()); out=[]
        for r in d['rows']:
            if not r['field'].startswith('depreciation'): continue
            vals=r.get('candidate_combinations') or {}
            if not all(v in (None,0,0.0) for v in vals.values()): continue
            fs=find_zip(Path(a.raw),r['stock_code'],r['year'],r['quarter']); x=dict(r); x['xbrl_file']=fs[-1] if fs else None; x['diagnosis']=diagnose_empty(zip_blob(fs[-1]),r['year'],r['quarter'],r['report_type']) if fs else {'reason':'d_file_missing','all_hits':[],'matching_hits':[]}; out.append(x)
        summary={'rows':len(out),'reason_counts':dict(collections.Counter(x['diagnosis']['reason'] for x in out)),'db_writes':0}; Path(a.out).write_text(json.dumps({'summary':summary,'rows':out},ensure_ascii=False,indent=2)); print(json.dumps(summary,ensure_ascii=False)); return
    if a.random_field_sample:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from db_compat import connect_primary_db
        conn=connect_primary_db(readonly=True,timeout=300)
        base=[]
        for r in conn.execute("""select stock_code,year,quarter,report_type,field,db_value,fnguide_value,compared_column
          from financial_field_verification where fnguide_value is not null and year between 2023 and 2025
          and field in ('depreciation','depreciation_amortization','capex') and report_type='CFS'
          order by stock_code,year,quarter""").fetchall():
            d=dict(zip(('stock_code','year','quarter','report_type','field','db_value','fnguide_value','compared_column'),r))
            if find_zip(Path(a.raw),d['stock_code'],d['year'],d['quarter']): base.append(d)
        rng=random.Random(a.seed); rows=[]
        for field in ('depreciation','depreciation_amortization','capex'):
            pool=[x for x in base if x['field']==field]
            ann=[x for x in pool if x['quarter']==0]; qtr=[x for x in pool if x['quarter'] in (1,2,3,4)]
            if len(ann)<60 or len(qtr)<40: raise SystemExit(f"insufficient {field}: annual={len(ann)} quarter={len(qtr)}")
            rows.extend(rng.sample(ann,60)+rng.sample(qtr,40))
        out=[]
        for idx, r in enumerate(rows, 1):
            fslist=find_zip(Path(a.raw),r['stock_code'],r['year'],r['quarter']); parsed=parse_xbrl(zip_blob(fslist[-1]),r['year'],r['quarter']); r['xbrl_values']={k:choose(parsed,k,r['report_type'],r['year'],r['quarter']) for k in TAGS}; r['xbrl_files']=fslist
            # For quarterly cells, use the same tag's prior-period difference when q1-q3.
            if r['quarter'] in (1,2,3):
                prev=find_zip(Path(a.raw),r['stock_code'],r['year'],r['quarter']-1) if r['quarter']>1 else []
                if prev:
                    pp=parse_xbrl(zip_blob(prev[-1]),r['year'],r['quarter']-1)
                    for k in TAGS:
                        cur=r['xbrl_values'].get(k); old=choose(pp,k,r['report_type'],r['year'],r['quarter']-1)
                        r['xbrl_values'][k]=cur-old if cur is not None and old is not None else None
            p=r['xbrl_values']; fg=r['fnguide_value']; near=lambda v: v is not None and abs(v-fg)<=max(2_000_000,abs(fg)*0.01)
            if r['field'].startswith('depreciation'):
                combos={'dep_ppe':p['ppe_dep'],'dep_ppe+rou':(p['ppe_dep'] or 0)+(p['rou_dep'] or 0),'dep_ppe+rou+amort':(p['ppe_dep'] or 0)+(p['rou_dep'] or 0)+(p['intangible_amort'] or 0),'dep_ppe+rou+amort+investment':(p['ppe_dep'] or 0)+(p['rou_dep'] or 0)+(p['intangible_amort'] or 0)+(p['invest_property_dep'] or 0),'da_total':p['da_total'],'adj_dep':p['adj_dep'],'adj_dep+adj_amort':(p['adj_dep'] or 0)+(p['adj_amort'] or 0)}
            else: combos={'capex_ppe':p['capex_ppe'],'capex_ppe+intangible':(p['capex_ppe'] or 0)+(p['capex_intangible'] or 0),'capex_ppe+intangible+rou':(p['capex_ppe'] or 0)+(p['capex_intangible'] or 0)+(p['capex_rou'] or 0)}
            r['matching_combinations']=[k for k,v in combos.items() if near(v)]; r['candidate_combinations']=combos; out.append(r)
            if idx % 50 == 0:
                print(f"processed {idx}/{len(rows)}", flush=True)
        summary={'seed':a.seed,'sample_per_field':100,'annual_per_field':60,'quarter_per_field':40,'population_with_xbrl':len(base),'sample_size':len(out),'db_writes':0,'by_field':{}}
        for f in ('depreciation','depreciation_amortization','capex'):
            rs=[x for x in out if x['field']==f]; c=collections.Counter(k for x in rs for k in (x['matching_combinations'] or ['none'])); summary['by_field'][f]={'sample':len(rs),'matches':dict(c),'top_match':c.most_common(1)[0] if c else None,'unexplained':sum(not x['matching_combinations'] for x in rs)}
        Path(a.out).write_text(json.dumps({'summary':summary,'rows':out},ensure_ascii=False,indent=2)); print(json.dumps(summary,ensure_ascii=False)); return
    if not a.sample: raise SystemExit('--sample or --random-field-sample required')
    rows=json.loads(Path(a.sample).read_text())["rows"]; out=[]; missing=0
    for r in rows:
        fslist=find_zip(Path(a.raw),r["stock_code"],r["year"],r["quarter"]); d=dict(r); d["xbrl_files"]=fslist
        if not fslist: d["xbrl_status"]="missing"; missing+=1; out.append(d); continue
        parsed=parse_xbrl(zip_blob(fslist[-1]),r["year"],r["quarter"]); d["xbrl_status"]="found"; d["xbrl_values"]={}
        fs=r["report_type"]
        for k in TAGS: d["xbrl_values"][k]=choose(parsed,k,fs,r["year"],r["quarter"])
        fg=r.get("fnguide_value"); tol=lambda x: x is not None and fg is not None and abs(x-fg)<=max(2_000_000,abs(fg)*0.01)
        if r["field"].startswith("depreciation"):
            p=d["xbrl_values"]; combos={"ppe":p["ppe_dep"],"ppe+rou":(p["ppe_dep"] or 0)+(p["rou_dep"] or 0),"ppe+rou+intangible":(p["ppe_dep"] or 0)+(p["rou_dep"] or 0)+(p["intangible_amort"] or 0)+(p["invest_property_dep"] or 0),"da_total":p["da_total"],"adjustments":(p["adj_dep"] or 0)+(p["adj_amort"] or 0)}
        else:
            p=d["xbrl_values"]; combos={"ppe":p["capex_ppe"],"ppe+intangible":(p["capex_ppe"] or 0)+(p["capex_intangible"] or 0),"ppe+intangible+rou":(p["capex_ppe"] or 0)+(p["capex_intangible"] or 0)+(p["capex_rou"] or 0)}
        d["matching_combinations"]=[k for k,v in combos.items() if tol(v)]
        out.append(d)
    summary={"sample_size":len(rows),"xbrl_found":len(rows)-missing,"xbrl_missing":missing,"db_writes":0}
    Path(a.out).write_text(json.dumps({"summary":summary,"rows":out},ensure_ascii=False,indent=2))
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__": main()
