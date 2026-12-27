"""Read-only parser for stored DART corporate-action documents."""
from __future__ import annotations
import json,re,zipfile
from bs4 import BeautifulSoup
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT.parent/'data_raw/dart_major_reports/session1_factor_events_20261109'
def clean_zip(path):
    with zipfile.ZipFile(path) as z:
        raw=' '.join(z.read(n).decode('utf8','ignore') for n in z.namelist() if n.lower().endswith(('.xml','.html','.htm')))
    return re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',raw))
def structured_zip(path):
    with zipfile.ZipFile(path) as z:
        raw='|'.join(z.read(n).decode('utf8','ignore') for n in z.namelist() if n.lower().endswith(('.xml','.html','.htm')))
    soup=BeautifulSoup(raw,'html.parser')
    return '|'.join(x.strip() for x in soup.stripped_strings if x.strip())
def _date(text,label):
    m=re.search(r'(?:'+label+r')[^0-9]{0,80}(20\d{2})\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})\s*일?',text)
    return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}' if m else None
def parse_text(text,rcept_no=None):
    title=' '.join(re.findall(r'(?:주식병합|주식분할|액면분할|액면병합|감자|무상증자|유상증자)[^ ]{0,20}',text[:12000]))
    if '주식병합' in text or '액면병합' in text: typ='merge'
    elif '주식분할' in text or '액면분할' in text: typ='split'
    elif '무상증자' in text: typ='bonus_issue'
    elif '유상증자' in text: typ='rights_issue'
    elif '감자' in text: typ='capital_reduction'
    else: typ=None
    pairs=[]; correction_original=None
    m0=re.search(r'최초제출일\s*[:：]?\s*(20\d{2}[년./-]\s*\d{1,2}[월./-]\s*\d{1,2}일?)',text)
    if m0: correction_original=m0.group(1)
    for pat in (r'(\d[\d,]*)\s*주\s*(?:를|당)\s*(\d[\d,]*)\s*주',r'감자전[^\d]{0,80}([\d,]+).*?감자후[^\d]{0,80}([\d,]+)',r'분할전[^\d]{0,80}([\d,]+).*?분할후[^\d]{0,80}([\d,]+)'):
        pairs += [(int(a.replace(',','')),int(b.replace(',',''))) for a,b in re.findall(pat,text)]
    if not pairs:
        for blob in re.findall(r'(\d{1,3}(?:,\d{3}){1,3})(\d{1,3}(?:,\d{3}){1,3})',text):
            a,b=blob
            if int(a.replace(',',''))>int(b.replace(',','')):
                pairs.append((int(a.replace(',','')),int(b.replace(',',''))))
    sh=re.search(r'감자전후 발행주식수(.{0,500})',text)
    if sh:
        nums=[int(v.replace(',','')) for v in re.findall(r'\d{1,3}(?:,\d{3})+',sh.group(1))]
        if len(nums)>=2: pairs.insert(0,(nums[-2],nums[-1]))
    ex=re.search(r'(?:발행주식총수|병합 전|분할 전)(.{0,180})',text)
    if ex:
        nums=[int(v.replace(',','')) for v in re.findall(r'\d{1,3}(?:,\d{3})+',ex.group(1))]
        if len(nums)>=2: pairs.insert(0,(nums[0],nums[1]))
    percent=[]
    for label in ('병합비율','분할비율','감자비율','배정비율','신주배정비율'):
        percent += [{'label':label,'value':float(v)} for v in re.findall(label+r'[^0-9]{0,80}(\d+(?:\.\d+)?)\s*%',text)]
        percent += [{'label':label,'value':float(v)} for v in re.findall(label+r'[^0-9]{0,80}(\d+(?:\.\d+)?)',text) if not re.search(label+r'[^0-9]{0,80}(\d+(?:\.\d+)?)\s*%',text)]
    ratio_text=[]
    for a,b in re.findall(r'(\d+(?:\.\d+)?)\s*주를[^|]{0,80}?(\d+(?:\.\d+)?)\s*주',text):
        ratio_text.append({'old_to_new':float(a)/float(b),'raw':f'{a}주를 {b}주'})
    factor=None; formula=None
    if ratio_text and typ in ('merge','capital_reduction'):
        factor=ratio_text[0]['old_to_new']; formula='disclosed_old_to_new'
    elif pairs and pairs[0][1]:
        old,new=pairs[0]; factor=(old/new if typ in ('merge','capital_reduction') else new/old); formula='old_shares/new_shares' if typ in ('merge','capital_reduction') else 'new_shares/old_shares'
    consistent=None
    if pairs and percent:
        old,new=pairs[0]; observed=100*(1-new/old); consistent=abs(observed-percent[-1]['value'])<=0.2
    return {'rcept_no':rcept_no,'event_type':typ,'title_excerpt':title,'share_pairs':pairs[:5],'percent_fields':percent,'ratio_text':ratio_text,'correction_original_submission_date':correction_original,'effective_date':_date(text,'효력(?:발생)?일|감자일|분할일|병합일'),'record_date':_date(text,'기준일|감자기준일|분할기준일|병합기준일'),'new_listing_date':_date(text,'신주(?:권)?상장(?:예정)?일|변경상장일'),'backward_price_factor_candidate':factor,'factor_formula':formula,'internal_consistency':consistent,'missing_fields':[]}
def parse_zip(path):
    return parse_text(structured_zip(path),Path(path).stem)
def main():
    out=[]
    for path in sorted(RAW.glob('*.zip')):
        r=parse_zip(path); r['raw_path']=str(path); r['missing_fields']=[k for k in ('event_type','effective_date','record_date','new_listing_date') if r.get(k) is None]; out.append(r)
    counts={'files':len(out),'event_type_success':sum(x['event_type'] is not None for x in out),'share_pair_success':sum(bool(x['share_pairs']) for x in out),'factor_success':sum(x['backward_price_factor_candidate'] is not None for x in out),'internal_consistency_pass':sum(x['internal_consistency'] is True for x in out),'internal_consistency_fail':sum(x['internal_consistency'] is False for x in out)}
    obj={'read_only':True,'db_writes':0,'api_calls':0,'counts':counts,'rows':out}
    import re
    missing=[x for x in out if x['event_type'] and x['backward_price_factor_candidate'] is None]
    for x in out:
        if x['internal_consistency'] is False: x['consistency_context']=x.get('title_excerpt')
    obj['missing_by_rcept_format']={'dart_major':sum(x['rcept_no'][8]!='9' for x in missing),'exchange_9xxxxx':sum(x['rcept_no'][8]=='9' for x in missing),'event_types':{k:sum(x['event_type']==k for x in missing) for k in ('capital_reduction','merge','bonus_issue','split')}}
    obj['format_notes']={'dart_major':'주요사항보고서 제목·번호 항목·표 셀에 감자전후 주식수와 감자비율/기준일이 나타남','exchange_9xxxxx':'주권매매거래정지해제·변경상장 안내 형식이며 병합 전후 주식수·효력발생일·신주권상장예정일 항목이 별도 표로 나타남'}
    obj['internal_consistency_failures']=[x for x in out if x['internal_consistency'] is False]
    target=ROOT/'research_outputs/corporate_action_doc_parse_v2_20261109.json'; target.write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(target),**counts},ensure_ascii=False))
if __name__=='__main__': main()
