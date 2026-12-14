"""Figures for the report. Requires only the small CSV tables under results/."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter
import pandas as pd
import numpy as np

ROOT=Path(__file__).resolve().parent
FIG=ROOT/'figures'
A=['Kademlia','Ping-pong']
C=['#146295','#C45719']
S=['stable','churn','shock']
SN=['Стабильная','Периодические\nотказы','Массовый\nотказ']
plt.rcParams.update({'font.size':10,'axes.titlesize':10.5,'axes.titleweight':'bold',
                     'font.family':'DejaVu Sans','axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,'axes.edgecolor':'0.8',
                     'axes.labelcolor':'#192935','text.color':'#192935','xtick.color':'#364652',
                     'ytick.color':'#364652','xtick.major.size':0,'ytick.major.size':0})
def load(name):
    return pd.read_csv(ROOT/'results'/f'{name}.csv')
def fmt(x,d=1):
    return f'{x:.{d}f}'.replace('.',',')
def ticks(x,_):
    return f'{x:g}'.replace('.',',')
def save(fig,name):
    fig.savefig(FIG/(name+'.png'),dpi=260,facecolor='white',bbox_inches='tight',pad_inches=.05)
    plt.close(fig)
def grid(ax):
    ax.set_axisbelow(True)
    ax.grid(axis='y',color='#d9e0e5',linewidth=.65)
    ax.yaxis.set_major_formatter(FuncFormatter(ticks))
def legend(fig,y=1.0,lines=False):
    items=[Line2D([0],[0],color=c,lw=2,ls='--' if i else '-') if lines else Patch(facecolor=c)
           for i,c in enumerate(C)]
    fig.legend(items,A,loc='upper center',ncol=2,frameon=False,bbox_to_anchor=(.5,y),fontsize=11)

def bars(df,metrics,dim,name):
    fig,axes=plt.subplots(*dim,figsize=(8,dim[0]*2.65+.35),squeeze=False)
    fig.subplots_adjust(hspace=.68,wspace=.27,top=.84 if dim[0]==2 else .72,bottom=.12 if dim[0]==2 else .20,left=.08,right=.986)
    legend(fig,1.015)
    for ax,(col,title,decimals) in zip(axes.flat,metrics):
        labels=S[1:] if col=='recovery_s' else S
        xs=np.arange(len(labels))
        grid(ax)
        ax.set_title(title,pad=7)
        maxval=df[col].max()
        if col=='messages_mean':
            ax.set_yscale('log')
            ax.set_ylim(1,43000)
            ax.set_yticks([1,10,100,1000,10000],['1','10','100','1 000','10 000'])
            ax.minorticks_off()
        else:
            ax.set_ylim(0,maxval*1.25)
            if col=='success_pct':
                ax.set_ylim(0,116)
                ax.set_yticks([0,25,50,75,100])
        for i,a in enumerate(A):
            Y=df[df.algorithm==a].set_index('scenario').loc[labels,col].values
            bx=ax.bar(xs+(.19 if i else -.19),Y,.35,color=C[i])
            for b,val in zip(bx,Y):
                txt=fmt(val,decimals if val<1000 and val!=100 else 0) if val else '0'
                offset=(3 if i else -3) if col=='success_pct' else 0
                ax.annotate(txt,(b.get_x()+b.get_width()/2,val),xytext=(offset,3),
                            textcoords='offset points',ha='center',fontsize=8.5,color=C[i],fontweight='bold')
        ax.set_xticks(xs,[SN[S.index(s)] for s in labels],fontsize=9)
        ax.tick_params(axis='y',labelsize=8.5)
        ax.margins(x=.08)
    save(fig,name)

def hist():
    df=load('hops')
    fig,axes=plt.subplots(1,3,figsize=(8,2.7),sharey=True)
    fig.subplots_adjust(wspace=.16,top=.74,bottom=.17)
    legend(fig,1.03)
    for ax,s,label in zip(axes,S,SN):
        grid(ax)
        for i,a in enumerate(A):
            data=df[(df.scenario==s)&(df.algorithm==a)].set_index('hops').pct.reindex(range(7),fill_value=0)
            ax.bar(np.arange(7)+(i-.5)*.39,data,width=.39,color=C[i])
        ax.set_xticks(range(7))
        ax.set_yticks([0,20,40,60,80,100])
        ax.set_title(label.replace('\n',' '),fontsize=9.6)
    axes[0].set_ylabel('Доля, %')
    fig.text(.51,-.015,'Число логических переходов',ha='center')
    save(fig,'distribution')

def curves(data,metrics,filename):
    fig,axes=plt.subplots(len(metrics),3,figsize=(8,2.04*len(metrics)+.5),squeeze=False)
    fig.subplots_adjust(top=.875,bottom=.1,hspace=.61,wspace=.14,left=.08,right=.98)
    legend(fig,1.01,True)
    for row,(col,label,limits,locs) in enumerate(metrics):
        for j,s in enumerate(S):
            ax=axes[row,j]
            grid(ax)
            if col=='messages_mean':
                ax.set_yscale('log')
                ax.minorticks_off()
            ax.set_ylim(*limits)
            ax.set_yticks(locs,[ticks(v,0) for v in locs] if not j else ['']*len(locs))
            if s=='shock':ax.axvspan(300,390,color='#edf0f3',zorder=-1)
            for i,a in enumerate(A):
                y=data[(data.scenario==s)&(data.algorithm==a)]
                ax.plot(y.t,y[col],color=C[i],lw=1.45 if not i else 1.15,
                        linestyle='-' if not i else (0,(4,2)),clip_on=True)
            ax.set_xlim(0,600)
            ax.set_xticks([0,200,400,600])
            ax.tick_params(labelsize=8.5)
            if row==0:ax.set_title(SN[j].replace('\n',' '),fontsize=9.5,pad=6)
        top=axes[row,1].get_position().y1
        fig.text(.51,top+(.046 if row==0 else .014),label,ha='center',va='bottom',
                 fontweight='bold',fontsize=10.4)
    fig.text(.52,.018,'Время моделирования, с',ha='center')
    save(fig,filename)

def restoration(time):
    events=load('events')
    fig,axes=plt.subplots(2,2,figsize=(8,5.25))
    fig.subplots_adjust(top=.855,bottom=.1,hspace=.77,wspace=.3)
    legend(fig,1.012,True)
    for col,(s,x0,x1) in enumerate([('churn',15,125),('shock',275,420)]):
        ax=axes[0,col]
        grid(ax)
        for i,a in enumerate(A):
            part=time[(time.scenario==s)&(time.algorithm==a)]
            ax.plot(part.t,part.success_pct,lw=2.3 if i==0 else 1.5,color=C[i],ls='--' if i else '-')
        ax.axhline(99,ls=':',lw=1.1,color='#41515e')
        for t in events[events.scenario==s].event_s.unique():
            if x0<=t<x1:ax.axvline(t,lw=.8,color='#7b878d',zorder=0)
        ax.set_ylim(91.5,100.9)
        ax.set_yticks([92,94,96,98,100])
        ax.set_xlim(x0,x1)
        ax.set_title(SN[col+1].replace('\n',' ')+', успех, %',fontsize=10)
        ax.set_xlabel('Время моделирования, с',fontsize=9.5)
        ax=axes[1,col]
        grid(ax)
        for i,a in enumerate(A):
            sub=events[(events.scenario==s)&(events.algorithm==a)]
            if col==0:
                ys=sub.groupby('event_s').recovery_s.mean()
            else:
                ys=sub.set_index('seed').recovery_s
            ax.plot(ys.index,ys,lw=2 if not i else 1.4,color=C[i],ls='--' if i else '-',
                    marker='o' if not i else 'x',ms=6 if not i else 5,mfc='white',mew=1.25)
        ax.set_title(['Восстановление по событиям, с','Восстановление по прогонам, с'][col],fontsize=10)
        ax.set_xlabel(['Начало отключения, с','Начальное значение (seed)'][col],fontsize=9.5)
        ax.set_xticks([30,120,210,300,390,480,570] if not col else list(ys.index))
        ax.set_ylim(*([(23,31),(75,100)][col]))
        ax.tick_params(labelsize=9)
    save(fig,'recovery')


def main():
    FIG.mkdir(exist_ok=True)
    df=load('summary')
    bars(df,[('hops_mean','Логические переходы',2),('latency_ms_mean','Задержка, мс',1),
             ('messages_mean','Сообщения на поиск, лог. шкала',1),('state','Записи на узел',1)],(2,2),'averages')
    bars(df,[('success_pct','Успешные запросы, %',2),('control','Служебные сообщения на узел в секунду',2),
             ('physical_messages_mean','Пересылки по рёбрам на поиск',1),
             ('recovery_s','Восстановление, с',1)],(2,2),'resilience')
    hist()
    time=load('time')
    curves(time,[('hops_mean','Переходы на успешный поиск',(1.5,5),[2,3,4,5]),
                 ('latency_ms_mean','Задержка, мс',(25,85),[30,45,60,75]),
                 ('messages_mean','Сообщения на поиск, логарифмическая шкала',(5,13000),[10,100,1000,10000])],'time_search')
    curves(time,[('success_pct','Успешные запросы, %',(89,101),[90,95,100]),
                 ('state','Записи в таблице на активный узел',(-5,155),[0,50,100,150]),
                 ('control','Служебные сообщения на узел в секунду',(-.25,6.1),[0,2,4,6])],'time_network')
    restoration(time)

if __name__=='__main__':
    main()
