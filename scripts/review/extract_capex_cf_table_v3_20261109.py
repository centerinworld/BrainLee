#!/usr/bin/env python3
"""Table-scoped DART document CapEx parser v3; read-only, no network/DB."""
from __future__ import annotations
import re, zipfile
from pathlib import Path
from bs4 import BeautifulSoup

TERMS=("유형자산","건설중인자산","토지","건물","구축물","기계장치","차량운반구","비품","집기","시설장치")
EXCLUDE=("무형자산","투자부동산","사용권","보증금","처분","매각")
def txt(n): return " ".join(n.stripped_strings)
def num(s):
 s=s.replace(',','').replace(' ','').strip()
 if not s or s in {'-','–','—'}: return None
 try: v=float(s.strip('()')); return -v if s.startswith('(') and s.endswith(')') else v
 except ValueError:return None
def unit(s):
 for u,m in [('백만원',1_000_000),('천원',1_000),('억원',100_000_000)]:
  if u in s:return u,m
 return '원',1
def scope(context):
 if '연결 현금흐름표' in context or '연결현금흐름표' in context:return 'CFS'
 if '별도 현금흐름표' in context or '별도현금흐름표' in context:return 'OFS'
 if '연결재무제표' in context and '재무제표' not in context.replace('연결재무제표',''):return 'CFS'
 if '재무제표' in context:return 'OFS'
 return 'scope_unknown'
def parse_html(raw):
 soup=BeautifulSoup(raw,'html.parser'); out=[]
 for no,t in enumerate(soup.find_all('table')):
  body=txt(t); prev=' '.join(txt(x) for x in t.find_all_previous(['h1','h2','h3','h4','p'],limit=12)[::-1]); context=prev+' '+body
  if ('투자활동으로 인한 현금흐름' not in body and '현금흐름표' not in context) or '투자활동' not in body: continue
  if any(x in prev[-500:] for x in ('유형자산 변동','유형자산의 변동','주석')): continue
  unit_context = body
  if not re.search(r'단위\s*[:：]', unit_context):
   nearby = [str(x) for x in t.find_all_previous(string=re.compile(r'단위\s*[:：]'), limit=3)]
   unit_context = " ".join(nearby[:1]) or context[-1200:]
  u,m=unit(unit_context)
  trs=t.find_all('tr'); headers=[]
  for tr in trs[:5]:
   h=[txt(c) for c in tr.find_all(['th','td','te'])]
   if h: headers.extend(h)
  rows=[]
  for tr in trs:
   cells=[txt(c) for c in tr.find_all(['th','td','te'])]
   if not cells:continue
   name=cells[0]
   if not any(x in name for x in TERMS) or not any(x in name for x in ('취득','증가','구입')) or any(x in name for x in EXCLUDE):continue
   vals=[num(x) for x in re.findall(r'\(?-?\d[\d,]*\)?|[-–—]',' | '.join(cells))]
   rows.append({'account_nm':name,'cells':cells,'values':vals,'normalized_values':[None if x is None else x*m for x in vals]})
  if rows:
   out.append({'table_no':no,'title':prev[-800:],'unit':u,'multiplier':m,'scope':scope(context),'headers':headers,'rows':rows})
 return out
def parse_zip(path):
 path=Path(path); tables=[]
 with zipfile.ZipFile(path) as z:
  for n in z.namelist():
   if n.lower().endswith(('.xml','.html','.htm')):
    raw=z.read(n); s=raw.decode('utf8',errors='ignore')
    if '<' not in s:s=raw.decode('cp949',errors='ignore')
    tables += [{'document':n,**x} for x in parse_html(s)]
 return {'path':str(path),'tables':tables}
def extract(path): return [r for t in parse_zip(path)['tables'] for r in t['rows']]
