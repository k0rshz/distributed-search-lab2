"""Small cases whose answers can be checked without running a large experiment."""
import unittest
from types import SimpleNamespace
import pandas as pd
from analyze import CFG, recovery
from simulate import Tables, distances, flood, lookup, schedule

class SimulationChecks(unittest.TestCase):
    def setUp(self):
        self.adj=[[1],[0,2],[1,3],[2]]
        self.dist=distances(self.adj)
        self.up=[True]*4
        self.cfg={**CFG,'alpha':1}
        self.routes=SimpleNamespace(ids=[0,1,2,3],rows=[[1],[0,2],[1,3],[2]])
    def test_distance(self):
        self.assertEqual(list(self.dist[0]),[0,1,2,3])
    def test_local(self):
        for result in (lookup(0,0,0,self.routes,self.up,self.dist,self.cfg),
                       flood(0,0,self.adj,self.up,self.cfg)):
            self.assertEqual(result[:5],(1,0,0,0,0))
    def test_flood(self):
        result=flood(0,3,self.adj,self.up,self.cfg)
        self.assertEqual(result[:5],(1,3,24,6,6))
    def test_triangle_duplicate(self):
        z=flood(0,2,[[1,2],[0,2],[0,1]],self.up,self.cfg)
        self.assertEqual(z[:4],(1,1,8,5))
    def test_depth(self):
        self.assertEqual(flood(0,3,self.adj,self.up,{**self.cfg,'ttl':2})[-1],'ttl')
    def test_owner_offline(self):
        self.up[-1]=False
        self.assertEqual(flood(0,3,self.adj,self.up,self.cfg)[-1],'offline')
        self.assertEqual(lookup(0,3,3,self.routes,self.up,self.dist,self.cfg)[-1],'offline')
    def test_referrals(self):
        z=lookup(0,3,3,self.routes,self.up,self.dist,self.cfg)
        self.assertEqual(z,(1,3,48,6,12,3,'ok'))
    def test_deadline(self):
        self.assertEqual(lookup(0,3,3,self.routes,self.up,self.dist,
                                {**self.cfg,'deadline_ms':47})[-1],'deadline')
    def test_parallel(self):
        self.routes.rows[0]=[1,2,3]
        z=lookup(0,3,3,self.routes,self.up,self.dist,CFG)
        self.assertEqual(z[:5],(1,1,24,6,12))
    def test_buckets(self):
        tab=Tables(list(range(16)),2,42)
        for u,peers in enumerate(tab.rows):
            self.assertNotIn(u,peers)
            self.assertEqual(len(peers),len(set(peers)))
            self.assertTrue(all(x<=2 for x in tab.sizes[u].values()))
        before=sum(map(len,tab.rows))
        self.assertEqual(tab.maintain(0,[True]*16,[],1),2*before)
        tab.maintain(0,[False]+[True]*15,[],1)
        self.assertTrue(all(0 not in contacts for contacts in tab.rows[1:]))
    def test_timing(self):
        for s,n in [('stable',0),('churn',19),('shock',1)]:
            data=list(schedule(s,CFG,401))
            departures=[(t,len(l)) for t,_,l,_ in data if l]
            self.assertEqual(len(departures),n)
            self.assertTrue(all(size==84 for _,size in departures))
            self.assertEqual(sum(data[-1][1]),1400)
            if s=='shock':self.assertEqual(departures,[(300,84)])
    def test_confirmation(self):
        w=pd.DataFrame({'scenario':'shock','algorithm':'Kademlia','seed':1,
                        't':[0,5,10,15,20],'success_pct':[100,95,99,100,100],
                        'left':[0,84,0,0,0]})
        self.assertEqual(recovery(w,w,5,99,2).recovery_s.iloc[0],15)
        self.assertTrue(recovery(w.iloc[:3],w.iloc[:3],5,99,2).censored.iloc[0])

if __name__=='__main__':
    unittest.main()
