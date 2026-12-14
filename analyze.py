"""Compute pooled, per-seed and time-window statistics from completed runs."""
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'config.json').read_text())
PAIR=['scenario','algorithm']
SAMPLE=PAIR+['seed']
SERIES=PAIR+['t']
SUCCESS=['hops','latency_ms','messages','physical_messages']


def combine(folder):
    q=pd.concat([pd.read_csv(folder/f'queries_{seed}.csv.gz') for seed in CFG['seeds']],ignore_index=True)
    s=pd.concat([pd.read_csv(folder/f'snapshots_{seed}.csv') for seed in CFG['seeds']],ignore_index=True)
    q['t']=(q.time_s//CFG['epoch_s']).astype(int)*CFG['epoch_s']
    s['t']=s.time_s
    # The sample SD of all per-peer snapshots requires first and second moments.
    s['entries']=s.state_mean*s.online
    s['squares']=s.state_sd**2*(s.online-1)+s.state_mean**2*s.online
    assert len(q)==len(CFG['seeds'])*3*2*CFG['requests']
    assert q.groupby(SAMPLE).size().eq(CFG['requests']).all()
    assert q.groupby(['scenario','seed','id']).size().eq(2).all()
    cols=['scenario','seed','id','time_s','source','owner','owner_online']
    assert q.iloc[::2][cols].reset_index(drop=True).equals(q.iloc[1::2][cols].reset_index(drop=True))
    assert q.ok.le(q.owner_online).all()
    assert (q[q.ok==1].latency_ms <= CFG['deadline_ms']).all()
    assert q[q.ok==1][SUCCESS].notna().all().all()
    assert (q.physical_messages>=q.messages).all()
    assert (s.groupby(SAMPLE).size()==CFG['duration_s']//CFG['epoch_s']).all()
    return q,s


def aggregate(q,s,group):
    x=q.groupby(group).agg(attempts=('ok','size'),successes=('ok','sum'),
                           total_messages=('messages','sum'))
    x['success_pct']=100*x.successes/x.attempts
    x['cost_including_failures']=x.total_messages/x.successes
    wins=q[q.ok==1].groupby(group)
    for metric in SUCCESS:
        for op in ('mean','std'):
            x[metric+'_'+op]=getattr(wins[metric],op)()
        x[metric+'_p95']=wins[metric].quantile(.95)
    y=s.groupby(group)[['entries','squares','online','maintenance','active_node_s']].sum()
    x['state']=y.entries/y.online
    x['state_sd']=np.sqrt(((y.squares-y.entries*y.entries/y.online)/(y.online-1)).clip(lower=0))
    x['control']=y.maintenance/y.active_node_s
    x['active']=s.groupby(group).online.mean()
    return x.reset_index()


def recovery(by_window,snapshots,step,threshold,consecutive):
    events=[]
    for key,sub in by_window.groupby(SAMPLE):
        scenario,algo,seed=key
        sub=sub.set_index('t').sort_index()
        starts=snapshots.query('scenario==@scenario and algorithm==@algo and seed==@seed and left>0').t.tolist()
        for start,end in zip(starts,starts[1:]+[int(sub.index.max()+step)]):
            good=0
            elapsed=None
            for t in range(start,end,step):
                ok=t in sub.index and sub.loc[t,'success_pct']>=threshold-1e-10
                good=good+1 if ok else 0
                if good==consecutive:
                    elapsed=t+step-start  # time of confirmation, never backdated
                    break
            events.append((*key,start,elapsed,end-start,elapsed is None))
    return pd.DataFrame(events,columns=SAMPLE+['event_s','recovery_s','observation_s','censored'])


def main():
    q,s=combine(ROOT/'data')
    out=ROOT/'results'
    out.mkdir(exist_ok=True)
    def save(table,name):
        table.to_csv(out/f'{name}.csv',index=False,float_format='%.9g',lineterminator='\n')
    summary=aggregate(q,s,PAIR)
    runs=aggregate(q,s,SAMPLE)
    time=aggregate(q,s,SERIES)
    windows=aggregate(q,s,SAMPLE+['t'])
    # Recovery relative to normal operation in experiment 1.
    normal=summary[summary.scenario=='stable'].success_pct
    assert normal.min()==normal.max()==100
    threshold=normal.min()-CFG['recovery_margin_pp']
    events=recovery(windows,s,CFG['epoch_s'],threshold,CFG['recovery_windows'])
    assert not events.censored.any(), 'Report right-censored events before computing averages'
    for table,cols in ((runs,SAMPLE),(summary,PAIR)):
        g=events.groupby(cols).recovery_s.agg(['mean','std','count'])
        aux=g.rename(columns={'mean':'recovery_s','std':'recovery_sd','count':'events'})
        new=table.join(aux,on=cols)
        for col in aux.columns: table[col]=new[col]
    # Success variation across independent runs; time variation of maintenance.
    ss=runs.groupby(PAIR).success_pct.std()
    cc=windows.groupby(PAIR).control.std()
    summary=summary.join(ss.rename('success_sd_pp'),on=PAIR).join(cc.rename('control_window_sd'),on=PAIR)
    dist=q[q.ok==1].groupby(PAIR+['hops']).size().rename('n').reset_index()
    dist['pct']=dist.n*100/dist.groupby(PAIR).n.transform('sum')
    reasons=q.groupby(PAIR+['cause']).size().rename('n').reset_index()
    for data,name in [(summary,'summary'),(runs,'runs'),(time,'time'),(windows,'windows'),
                      (events,'events'),(dist,'hops'),(reasons,'outcomes')]:
        save(data,name)
    print(summary.round(4).to_string(index=False))
    print(events.groupby(PAIR)['recovery_s'].describe().round(2).to_string())


if __name__=='__main__':
    main()
