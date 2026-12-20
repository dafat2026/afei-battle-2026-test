"""2026 share ledger. Yahoo Close and distributions are split-normalized."""
import pandas as pd
import math
BASE='2025-12-31'; INITIAL=10_000_000

def holding(d, cal, budget, fx, foreign=False):
    d=d.sort_index(); splits=d['Stock Splits'].replace(0,1)
    if (splits<=0).any(): raise ValueError('invalid split')
    future=splits.iloc[::-1].cumprod().iloc[::-1]/splits
    prices=d.Close*future
    distributions=(d.Dividends+d.get('Capital Gains',0))*future
    if not (prices>0).all() or not (distributions>=0).all(): raise ValueError('invalid price/distribution')
    start=pd.Timestamp(BASE); rate=lambda t: float(fx.loc[t]) if foreign else 1.
    shares=budget/(float(prices.loc[start])*rate(start)); cost=budget; events=[dict(date=BASE,type='initial',price=float(prices.loc[start]),shares=shares,fx=rate(start),amount=budget)]
    values=[]; counts=[]; costs=[]; last=float(prices.loc[start])
    for t in cal:
        if t in d.index:
            last=float(prices.loc[t]); split=float(splits.loc[t]); div=float(distributions.loc[t]); date=t.strftime('%Y-%m-%d')
            if t>start:
                if split!=1:
                    shares*=split; events.append(dict(date=date,type='split',ratio=split,shares=shares))
                if div:
                    amount=shares*div; added=amount/last; shares+=added; cost+=amount*rate(t)
                    events.append(dict(date=date,type='dividend',per_share=div,price=last,amount=amount,fx=rate(t),added=added,shares=shares))
        values.append(shares*last*rate(t)); counts.append(shares); costs.append(cost)
    return pd.Series(values,index=cal),dict(shares=counts,cost_twd=costs,values_twd=values,events=events)

def calculate(raw,idx,cal,players,bench,ticker):
    fx=raw['TWD=X'].Close.reindex(cal).ffill(); assert (fx>0).all()
    series={}; ledger={}; risk={}
    for n,w in (players|bench).items():
        total=pd.Series(0.,index=cal); ledger[n]={}
        for k,weight in w.items():
            budget=INITIAL*weight
            if k=='現金': v=pd.Series(budget,index=cal); detail=dict(values_twd=v.tolist(),events=[])
            elif k=='台股大盤':
                s=idx.TAIEX_Total_Return.reindex(cal).ffill(); v=budget*s/s.iloc[0]; detail=dict(values_twd=v.tolist(),events=[])
            else: v,detail=holding(raw[ticker(k)],cal,budget,fx,not k[0].isdigit())
            total+=v; ledger[n][k]=detail
        # Legacy contest penalty, not a real trade or share adjustment.
        if n=='美股小韭菜': total-=2_000_000
        if not total.map(math.isfinite).all(): raise ValueError(n+' invalid equity')
        series[n]=((total/INITIAL-1)*100).round(6).tolist()
        dd=(total/total.cummax()-1)*100
        risk[n]=dict(equity_twd=total.tolist(),mdd=dd.cummin().tolist())
    return series,ledger,risk
