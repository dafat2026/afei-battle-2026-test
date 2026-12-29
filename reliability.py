"""Session-aware validation and publication metadata for the 2026 test season."""
import pandas as pd
import exchange_calendars as xc
from datetime import datetime
from zoneinfo import ZoneInfo
BASE='2025-12-31'; END='2026-12-31'
# Confirmed Taiwan market closures; never infer closure from missing quotes.
TW_CLOSURES = {'2026-07-10': '巴威颱風', '2026-10-23': '薔琵颱風'}
def sessions(key, end):
    c=xc.get_calendar('XTAI' if key=='tw' else 'XNYS')
    dates=c.sessions_in_range(BASE,end)
    if key=='tw': dates=dates.difference(pd.DatetimeIndex(list(TW_CLOSURES)))
    return dates

def targets(now):
    now=pd.Timestamp(now).tz_convert('UTC'); out={}
    for key,name in [('tw','XTAI'),('us','XNYS')]:
        c=xc.get_calendar(name); days=sessions(key,min(END,now.date().isoformat()))
        out[key]=max(s for s in days if c.session_close(s)<=now).strftime('%Y-%m-%d')
    return out

def market(t): return 'tw' if t.endswith(('.TW','.TWO')) or t=='^TWII' else 'us'
def validate(raw,idx,target):
    for t,d in raw.items():
        if not d.index.is_unique or pd.Timestamp(BASE) not in d.index or not (d.Close>0).all(): raise ValueError(t+' invalid prices')
        if t=='TWD=X':
            if 'fx' in target:
                if d.index[-1]!=pd.Timestamp(target['fx']): raise ValueError('FX cutoff mismatch')
            elif d.index[-1]<pd.Timestamp(max(target.values()))-pd.Timedelta(days=1): raise ValueError('FX stale')
            continue
        k=market(t); expected=sessions(k,target[k]); missing=expected.difference(d.index)
        if len(missing): raise ValueError(f'{t} missing sessions: {missing.tolist()}')
    expected=sessions('tw',target['tw'])
    if not idx.index.is_unique or len(expected.difference(idx.index)) or not (idx.TAIEX_Total_Return>0).all(): raise ValueError('TWSE total return index incomplete')

def decorate(html,meta):
    import re,html as h
    stamp=meta['updated_at']; text=f'最後成功行情更新（台灣時間）：{stamp}｜台股：{meta["tw"]}｜美股：{meta["us"]}'
    block='<p id="updateHealth" style="font-size:14px;color:#aabbd0;line-height:1.7">'+h.escape(text)+'</p>'
    html=re.sub(r'<p id="updateHealth"[^>]*>.*?</p>','',html,flags=re.S)
    return html.replace('<p id="status"></p>','<p id="status"></p>'+block).replace('V1.7.1','V1.7.3').replace('V1.7.2','V1.7.3')
