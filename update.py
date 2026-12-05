import csv, datetime as dt, io, json, re, time, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
import argparse
ROOT=Path(__file__).resolve().parent
FILE=ROOT/'archive.json'
PRODUCTS=('IF','IH','IC','IM')
FIELDS=('long','short','dl','ds')
CITIC={'中信期货','中信期货(代客)','中信期货（代客）','中信期货有限公司'}
def parse(raw,date,product):
    text=raw.decode('gb18030') if isinstance(raw,bytes) else raw
    rows={}
    for row in csv.reader(io.StringIO(text)):
        row=[x.strip().lstrip('\ufeff') for x in row]
        if len(row)<12 or not re.fullmatch(product+r'\d{4}',row[1],re.I) or not row[2].isdigit() or not 1<=int(row[2])<=20: continue
        if row[0].replace('-','').replace('/','')!=date.replace('-',''): raise ValueError('交易日不符')
        rank=int(row[2]); contract=row[1].upper()
        if rank in rows.setdefault(contract,{}): raise ValueError('重复排名')
        entries=[]
        for k in (6,9):
            name=row[k]
            if not name or name in ('-','--'): continue
            def num(v):
                v=v.replace(',','').strip()
                if not re.fullmatch(r'[+-]?\d+',v): raise ValueError('持仓字段缺失: '+str(row))
                return int(v)
            qty,delta=num(row[k+1]),num(row[k+2]);
            if qty<0: raise ValueError('负持仓')
            entries.append((k,name,qty,delta))
        rows[contract][rank]=entries
    if not rows: raise ValueError('无有效排名记录')
    totals={g:dict.fromkeys(FIELDS,0) for g in ('citic','other','all')}; coverage=[]
    for contract,ranks in sorted(rows.items()):
        counts={6:0,9:0}; found={6:False,9:False}; names={6:set(),9:set()}
        for entries in ranks.values():
            for side,name,qty,delta in entries:
                if name in names[side]: raise ValueError('同方向会员重复')
                names[side].add(name); counts[side]+=1
                group='citic' if name in CITIC else 'other'; found[side]|=group=='citic'
                for g in (group,'all'):
                    totals[g]['long' if side==6 else 'short']+=qty
                    totals[g]['dl' if side==6 else 'ds']+=delta
        if not all(counts.values()): raise ValueError('单侧排名缺失 '+contract)
        coverage.append({'contract':contract,'long_count':counts[6],'short_count':counts[9],'citic_long':found[6],'citic_short':found[9]})
    return {'groups':totals,'coverage':coverage}

def fetch(date, product):
    d = dt.date.fromisoformat(date)
    path = f'/sj/ccpm/{d:%Y%m}/{d:%d}/{product}_1.csv'

    url = 'http://www.cffex.com.cn' + path

    req = urllib.request.Request(
        url,
        headers={
            'User-Agent': 'Mozilla/5.0',
            'Referer': 'http://www.cffex.com.cn/cn/index.html',
            'Accept': '*/*'
        }
    )

    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()

    try:
        out = parse(raw, date, product)
    except UnicodeDecodeError:
        out = parse(raw.decode('utf-8-sig'), date, product)

    out['source'] = url
    return out


def save(archive):
    FILE.write_text(json.dumps(archive,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'data.js').write_text('window.MARKET_DATA = '+json.dumps(archive,ensure_ascii=False).replace('</','<\\/')+';\n',encoding='utf-8')

def main():
    p=argparse.ArgumentParser();p.add_argument('--days',type=int,default=7);p.add_argument('--date'); args=p.parse_args()
    archive=json.loads(FILE.read_text(encoding='utf-8')) if FILE.exists() else {'days':{},'attempt':None}
    now=dt.datetime.now(ZoneInfo('Asia/Shanghai')); today=now.date(); dates=[dt.date.fromisoformat(args.date)] if args.date else [today-dt.timedelta(days=i) for i in range(args.days)]; errors=[]
    for d in dates:
        if d.weekday()>=5 and not args.date: continue
        date=d.isoformat(); existing=archive['days'].get(date,{})
        if not args.date and all(s in existing for s in PRODUCTS): continue
        for s in PRODUCTS:
            try: existing[s]=fetch(date,s); print(date,s,'OK',flush=True)
            except Exception as e: errors.append(f'{date} {s}: {str(e)[:180]}'); print(errors[-1],flush=True)
            time.sleep(.35)
        if existing: archive['days'][date]=existing
    archive['attempt']={'time':now.isoformat(timespec='seconds'),'errors':errors};save(archive)
if __name__=='__main__':main()
