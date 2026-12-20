import argparse, json, re, time, os
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
from finance import calculate
P=Path(__file__).resolve().parent
BASE='2025-12-31'; END='2026-12-31'
def read(f): return pd.read_csv(f,parse_dates=['Date'],float_precision='round_trip').set_index('Date').sort_index()
def ticker(k): return 'BRK-B' if k=='BRKB' else k+('.TWO' if k in {'5314','3105','00937B'} else '.TW') if k[0].isdigit() else k
def retry(fn):
 for i in range(3):
  try: return fn()
  except Exception:
   if i==2: raise
   time.sleep(5*(i+1))
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--offline',action='store_true'); a=ap.parse_args()
 html=(P/'index.html').read_text(); old=json.loads(re.search(r'<script type="application/json" id="market">(.*?)</script>',html,re.S)[1]); players=old['players']; bench={n:{n:1} for n in old['bench']}; keys=set(k for w in (players|bench).values() for k in w)-{'現金','台股大盤'}; tickers={ticker(k) for k in keys}|{'TWD=X','^TWII'}
 now=datetime.now(ZoneInfo('Asia/Taipei')); cutoff=min(END,(now.date() if now.hour>=16 else now.date()-timedelta(days=1)).isoformat()); raw={}; idx=read(P/'index_history.csv')
 if not a.offline:
  import yfinance as yf, requests, exchange_calendars as xc
  # Full season refresh avoids mixing adjusted prices across dividend adjustments.
  def fetch(t):
   d=yf.Ticker(t).history(start=BASE,end=(pd.Timestamp(cutoff)+pd.Timedelta(days=1)).strftime('%Y-%m-%d'),auto_adjust=False,actions=True,timeout=25); d.index=d.index.tz_localize(None); d.index.name='Date'
   if d.empty: raise ValueError(t+' empty')
   return d
  for t in sorted(tickers):
   raw[t]=retry(lambda:fetch(t)); print(t,len(raw[t]),raw[t].index[-1],flush=True)
  for month in pd.period_range(pd.Timestamp(old['dates'][-1]).to_period('M'),pd.Timestamp(cutoff).to_period('M'),freq='M'):
   def get():
    r=requests.get('https://www.twse.com.tw/indicesReport/MFI94U',params={'response':'json','date':month.start_time.strftime('%Y%m%d')},timeout=30); r.raise_for_status(); j=r.json(); assert j['stat']=='OK'; return j['data']
   rows=[]
   for date,value,*_ in retry(get):
    y,m,d=map(int,date.split('/')); rows.append((pd.Timestamp(y+1911,m,d),float(value.replace(',',''))))
   new=pd.DataFrame(rows,columns=['Date','TAIEX_Total_Return']).set_index('Date'); idx=pd.concat([idx,new]); idx=idx[~idx.index.duplicated(keep='last')].sort_index()
  for t,d in raw.items():
   if t=='TWD=X': continue
   cal=xc.get_calendar('XTAI' if t.endswith(('.TW','.TWO')) or t=='^TWII' else 'XNYS'); end=pd.Timestamp(cutoff)
   if cal.name=='XNYS': end=min(end,pd.Timestamp(datetime.now(ZoneInfo('America/New_York')).date()-timedelta(days=1)))
   expected=cal.sessions_in_range(pd.Timestamp(old['dates'][-1]),end).tz_localize(None); missing=expected.difference(d.index)
   if len(missing): raise ValueError(f'{t} missing sessions {missing.tolist()}')
  expected=xc.get_calendar('XTAI').sessions_in_range(pd.Timestamp(old['dates'][-1]),pd.Timestamp(cutoff)).tz_localize(None)
  if len(expected.difference(idx.index)): raise ValueError('TWSE index missing sessions')
 else:
  raw={t:read(P/'market_data'/f'{t}.csv') for t in tickers}; cutoff=old['dates'][-1]
 for t,d in raw.items():
  if not d.index.is_unique or pd.Timestamp(BASE) not in d.index or not (d['Close']>0).all(): raise ValueError(t+' invalid data')
  if t=='TWD=X' and (pd.Timestamp(cutoff)-d.index[-1]).days>4: raise ValueError('FX stale')
 # Use common completed date across markets; do not publish a partial same-day US session.
 if not a.offline:
  cutoff=min(cutoff,max(d.index[-1].strftime('%Y-%m-%d') for t,d in raw.items() if t!='TWD=X'))
  us_end=pd.Timestamp(datetime.now(ZoneInfo('America/New_York')).date()-timedelta(days=1))
  for t in raw:
   if t!='TWD=X' and not t.endswith(('.TW','.TWO')) and t!='^TWII': raw[t]=raw[t].loc[:us_end]
 if cutoff<old['dates'][-1]: raise ValueError('date regression')
 cal=pd.date_range(BASE,cutoff); data=dict(old); data['dates']=cal.strftime('%Y-%m-%d').tolist()
 data['series'],ledger,risk=calculate(raw,idx,cal,players,bench,ticker)
 data['risk']=risk
 data['source']='V1.7 股數帳務試算｜除息日再投入｜小韭菜沿用扣20百分點'
 payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'); html=re.sub(r'(<script type="application/json" id="market">).*?(</script>)',lambda m:m[1]+payload+m[2],html,flags=re.S).replace('V1.6','V1.7')
 (P/'ledger.json').write_text(json.dumps({'dates':data['dates'],'holdings':ledger,'risk':risk},ensure_ascii=False,separators=(',',':')))
 for t,d in raw.items():
  if not a.offline: d.to_csv(P/'market_data'/f'{t}.csv')
 idx.to_csv(P/'index_history.csv'); (P/'market.json').write_text(payload); (P/'index.html').write_text(html); print('Updated',cutoff)
if __name__=='__main__': main()
