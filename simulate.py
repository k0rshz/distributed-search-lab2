"""Paired, time-stepped DHT experiment. All times are simulated, never wall-clock times."""
import argparse
import csv
import gzip
import json
import random
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import networkx as nx

ROOT = Path(__file__).resolve().parent
SCENARIOS = ("stable", "churn", "shock")
ALGOS = ("Kademlia", "Ping-pong")
QUERY = ("scenario","seed","id","time_s","source","owner","owner_online","algorithm",
         "ok","hops","latency_ms","messages","physical_messages","rounds","cause")
SAMPLES = ("scenario","seed","time_s","algorithm","online","left","returned",
           "state_mean","state_sd","maintenance","active_node_s")


def distances(adj):
    """Unweighted physical distances. Routers are independent of their local applications."""
    rows = []
    for src in range(len(adj)):
        row = bytearray([255])*len(adj)
        row[src] = 0
        q = deque([src])
        while q:
            u = q.popleft()
            for v in adj[u]:
                if row[v] == 255:
                    row[v] = row[u]+1
                    q.append(v)
        assert 255 not in row
        rows.append(row)
    return rows


def flood(src, owner, adj, up, cfg):
    """Level-synchronous PING: one forward per live peer, duplicates still cost traffic.
    The unique owner additionally sends PONG. No global cancellation of the broadcast.
    """
    if src == owner:
        return (1, 0, 0, 0, 0, 0, "ok")
    seen = bytearray(len(adj))
    seen[src] = 1
    front = [src]
    messages = 0
    hop = None
    depth = 0
    for depth in range(1, cfg["ttl"]+1):
        nxt = []
        add = nxt.append
        for u in front:
            # One request per adjacent link except the incoming edge.
            messages += len(adj[u]) - (u != src)
            for v in adj[u]:
                if not seen[v] and up[v]:
                    seen[v] = 1
                    add(v)
        if hop is None and seen[owner]:
            hop = depth
        if not nxt:
            break
        front = nxt
    if hop is None:
        return (0, "", "", messages, messages, depth, "offline" if not up[owner] else "ttl")
    messages += hop
    ms = 2*hop*cfg["link_ms"]
    if ms > cfg["deadline_ms"]:
        return (0, "", "", messages, messages, depth, "deadline")
    return (1, hop, ms, messages, messages, depth, "ok")


class Tables:
    """Warm start with uniformly sampled contacts. Maintenance has no global refill."""
    def __init__(self, ids, k, seed):
        self.ids, self.k = ids, k
        rng = random.Random(seed)
        self.rows, self.sizes = [], []
        for u, uid in enumerate(ids):
            buckets = {}
            for v, vid in enumerate(ids):
                if u != v:
                    b = (uid ^ vid).bit_length()-1
                    buckets.setdefault(b, []).append(v)
            selected = {b:rng.sample(vs,min(k,len(vs))) for b,vs in buckets.items()}
            self.rows.append([v for vs in selected.values() for v in vs])
            self.sizes.append({b:len(vs) for b,vs in selected.items()})

    def add(self, u, v):
        if v == u:
            return
        b = (self.ids[u]^self.ids[v]).bit_length()-1
        if self.sizes[u].get(b,0) < self.k and v not in self.rows[u]:
            self.rows[u].append(v)
            self.sizes[u][b] = self.sizes[u].get(b,0)+1

    def maintain(self, epoch, up, returned, phases):
        count = 0
        for u in returned:
            # Persisted addresses on restart; HELLO and, when possible, reply.
            for v in self.rows[u]:
                count += 1
                if up[v]:
                    count += 1
                    self.add(v,u)
        for u in range(epoch % phases,len(up),phases):
            if not up[u]:
                continue
            live = []
            for v in self.rows[u]:
                count += 1
                if up[v]:
                    count += 1
                    live.append(v)
                else:
                    b = (self.ids[u]^self.ids[v]).bit_length()-1
                    self.sizes[u][b] -= 1
            self.rows[u] = live
        return count


def lookup(src, key, owner, routes, up, dist, cfg):
    """Iterative FIND_VALUE. Only the addressed peer checks its local value.
    A round dispatches <= alpha probes. All emitted RPCs finish, even after success.
    """
    if src == owner:
        return (1,0,0,0,0,0,"ok")
    ids, rows = routes.ids, routes.rows
    nearest = lambda v: ids[v] ^ key
    known = {v:1 for v in rows[src]}
    tried = set()
    elapsed = messages = physical = rounds = 0
    k, alpha = cfg["k"], cfg["alpha"]
    while elapsed < cfg["deadline_ms"]:
        top = sorted(known, key=nearest)[:k]
        group = [v for v in top if v not in tried][:alpha]
        if not group:
            break
        rounds += 1
        wait, found = 0, None
        for v in group:
            tried.add(v)
            links = dist[src][v]
            rtt = 2*links*cfg["link_ms"]
            copies = 1 + int(up[v])
            messages += copies
            physical += copies*links
            if not up[v] or rtt > cfg["rpc_timeout_ms"]:
                wait = max(wait,cfg["rpc_timeout_ms"])
                del known[v]
                continue
            wait = max(wait,rtt)
            if v == owner:
                found = (known[v],elapsed+rtt)
            else:
                for w in sorted(rows[v],key=nearest)[:k]:
                    if w != src and w not in tried:
                        known.setdefault(w,known[v]+1)
        if found is not None:
            if found[1] <= cfg["deadline_ms"]:
                return (1,*found,messages,physical,rounds,"ok")
            elapsed = found[1]
            break
        elapsed += wait
    cause = "offline" if not up[owner] else ("deadline" if elapsed >= cfg["deadline_ms"] else "exhausted")
    return (0,"","",messages,physical,rounds,cause)


def schedule(scenario, cfg, seed):
    n, step = cfg["nodes"], cfg["epoch_s"]
    lost = round(n*cfg["failure_percent"]/100)
    rng = random.Random(seed+80000)
    back = [0]*n
    for t in range(0,cfg["duration_s"],step):
        returned = [v for v in range(n) if t and back[v] == t]
        leave = []
        churn = scenario=="churn" and t>0 and t%cfg["churn_interval_s"]==0
        shock = scenario=="shock" and t==cfg["shock_start_s"]
        if churn or shock:
            leave = rng.sample([v for v in range(n) if back[v]<=t],lost)
            for v in leave:
                back[v] = t+(rng.choice(cfg["churn_offline_s"]) if churn else
                             rng.randrange(cfg["shock_return_min_s"],cfg["shock_return_max_s"]+1,step))
        yield t, [x<=t for x in back], leave, returned


def simulate(seed,cfg,directory):
    n = cfg["nodes"]
    graph = nx.random_regular_graph(cfg["degree"],n,seed=seed)
    assert nx.is_connected(graph)
    adj = [sorted(graph[u]) for u in range(n)]
    dist = distances(adj)
    rng = random.Random(seed+10000)
    ids = [rng.getrandbits(cfg["key_bits"]) for _ in range(n)]
    assert len(set(ids))==n
    # Same key/time and preferred source in the three scenarios.
    load = []
    for _ in range(cfg["requests"]):
        key = rng.getrandbits(cfg["key_bits"])
        owner = min(range(n),key=lambda v:ids[v]^key)
        load.append((rng.random()*cfg["duration_s"],rng.randrange(n),key,owner))
    load.sort()
    step = cfg["epoch_s"]
    with gzip.open(directory/f"queries_{seed}.csv.gz","wt",newline="",encoding="utf-8") as qf, \
            open(directory/f"snapshots_{seed}.csv","w",newline="",encoding="utf-8") as sf:
        queries, snapshots = csv.writer(qf),csv.writer(sf)
        queries.writerow(QUERY)
        snapshots.writerow(SAMPLES)
        for scenario in SCENARIOS:
            routes = Tables(ids,cfg["k"],seed+20000)
            pos = 0
            rpc_rng = random.Random(seed+30000)
            for t,up,left,returned in schedule(scenario,cfg,seed):
                cost = routes.maintain(t//step,up,returned,cfg["probe_period_s"]//step)
                online = [v for v in range(n) if up[v]]
                for algorithm,table,extra in zip(ALGOS,(routes.rows,adj),(cost,0)):
                    sizes = [len(table[u]) for u in online]
                    avg = sum(sizes)/len(sizes)
                    sd = (sum((x-avg)**2 for x in sizes)/(len(sizes)-1))**0.5
                    snapshots.writerow([scenario,seed,t,algorithm,len(online),len(left),len(returned),
                                         round(avg,8),round(sd,8),extra,len(online)*step])
                while pos<len(load) and load[pos][0] < t+step:
                    stamp,src,key,owner = load[pos]
                    if not up[src]:
                        src = rpc_rng.choice(online)
                    record = [scenario,seed,pos,round(stamp,8),src,owner,int(up[owner])]
                    queries.writerow(record+[ALGOS[0],*lookup(src,key,owner,routes,up,dist,cfg)])
                    queries.writerow(record+[ALGOS[1],*flood(src,owner,adj,up,cfg)])
                    pos += 1
            assert pos==len(load)
            print(seed,scenario,pos,flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--config",type=Path,default=ROOT/"config.json")
    parser.add_argument("--output",type=Path,default=ROOT/"data")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    cfg = json.loads(args.config.read_text())
    assert cfg["duration_s"]%cfg["epoch_s"]==cfg["probe_period_s"]%cfg["epoch_s"]==0
    assert max(cfg["churn_offline_s"]) < cfg["churn_interval_s"]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs = [pool.submit(simulate,seed,cfg,args.output) for seed in cfg["seeds"]]
        for task in jobs:
            task.result()


if __name__=="__main__":
    main()
