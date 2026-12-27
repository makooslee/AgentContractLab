"""One reproducible offline pipeline: real process restart, sealed output,
trusted verification, immutable graph and blocking. No model calls."""
import argparse, html, json, secrets, sqlite3
from pathlib import Path
from artifact_snapshot import SnapshotStore
from dependency_controller import DependencyController
from integrated_kernel_candidate import command_hash, fixture_argv, run_fixture_check
from session_adapter_fixture import FixtureAdapter, AdapterError
from state_kernel_candidate import TransitionError

def run(out):
    out.mkdir(mode=0o700, exist_ok=False)
    graph={"plan":[],"build":["plan"],"review":["build"],"broken":["plan"],"publish":["broken"]}
    key=secrets.token_bytes(32)
    db=out/"events.sqlite"; checkpoint=out/"checkpoint.sqlite"
    c=DependencyController(db,run_id="offline-demo",key=key,graph=graph)
    store=SnapshotStore(out/"sealed"); leases={}; paths={}; source={}; checks=[]
    def check(name, passed, detail):
        checks.append({"name":name,"passed":bool(passed),"detail":detail})
        if not passed:raise AssertionError(name)
    def queue(task,body):
        p=out/(task+".txt"); p.write_text(body)
        digest=store.seal(p); path=store.path_for(digest)
        source[task]=p;paths[task]=path
        lease=c.claim(task,"controller");leases[task]=lease
        c.append(lease,task+":queue","queued",{"command_hash":command_hash(fixture_argv(path))})
    def complete(task):
        l=leases[task];p=paths[task]
        c.append(l,task+":run","running",{})
        c.append(l,task+":claim","claimed_done",{"artifact_hash":p.name})
        r=run_fixture_check(p,run_id=c.run_id,task_id=task,key=key)
        if r["exit_code"]!=0:
            c.append(l,task+":fail","failed",{"reason":"independent_checker_failed"})
            return False
        return c.verify(l,task+":verify",r,artifact_path=p)
    try:
        for task in graph:queue(task,("INVALID: " if task=="broken" else "AGENTLAB: ")+task)
        try:c.append(leases["build"],"early-build","running",{})
        except TransitionError:rejected=True
        else:rejected=False
        check("依赖未验收时拒绝执行",rejected,"build")
        a=FixtureAdapter(out,session_id="offline-demo-session",dbpath=checkpoint)
        try:
            pid=a.proc.pid
            a.request("plan",{"stage":"plan"})
            a.request("prepare",{"stage":"prepare"})
            check("同一常驻进程两次请求",a.proc.pid==pid,"PID "+str(pid))
            try:a.request("build",{"stage":"build"},fault_after_commit=True)
            except AdapterError:lost=True
            else:lost=False
        finally:a.close()
        check("故障注入：提交后未收到回执",lost and a.proc.returncode==88,"exit 88")
        a=FixtureAdapter(out,session_id="offline-demo-session",dbpath=checkpoint)
        try:reply=a.request("build",{"stage":"build"})
        finally:a.close()
        with sqlite3.connect(checkpoint) as d: executions=d.execute("SELECT count(*) FROM executed").fetchone()[0]
        check("原会话恢复，无重复执行",reply["replayed"] and executions==3,"3 durable executions")
        check("独立验收后放行下游",complete("plan") and c.overview()["build"]["ready"],"plan → build")
        original=store.read(paths["build"].name)
        source["build"].write_text("agent replaced original")
        check("快照与源文件隔离",store.read(paths["build"].name)==original,"SHA-256 "+paths["build"].name[:12])
        check("构建与复核真实验收",complete("build") and complete("review"),"2 independent subprocess checks")
        check("失败阻断发布",not complete("broken") and c.overview()["publish"]["blocked_by"]==["broken"],"publish remains queued, not executed")
        before=c.overview(); c.close()
        c=DependencyController(db,run_id="offline-demo",key=key,graph=graph)
        check("重启后状态完全保留",before==c.overview(),"SQLite durable journal")
        events=[{"seq":seq,"task":json.loads(task)[1],"kind":kind,"id":eid}
                for seq,task,kind,eid in c.db.execute("SELECT seq,task_id,kind,event_id FROM events ORDER BY seq")]
        return {"mode":"REAL_LOCAL_CONTROLLED_FIXTURE","production_ready":False,"model_calls":0,
                "graph":graph,"tasks":c.overview(),"checks":checks,"events":events,
                "durable_fixture_executions":executions,"capabilities":json.loads(Path(__file__).with_name("cli-capability-proof.json").read_text())}
    finally:c.close();store.close()

def render(p):
    e=html.escape
    statuses={"verified":"已验收","failed":"验收失败","queued":"等待/阻断"}
    rows="".join(f'<tr><td>{e(t)}</td><td>{e(", ".join(p["graph"][t]) or "—")}</td><td><b class="{v["state"]}">{statuses.get(v["state"],v["state"])}</b></td><td>{e(", ".join(v["blocked_by"]) or "—")}</td></tr>' for t,v in p["tasks"].items())
    checks="".join(f'<li><b>PASS</b><span>{e(c["name"])}</span><small>{e(c["detail"])}</small></li>' for c in p["checks"])
    events="".join(f'<tr><td>{x["seq"]}</td><td>{e(x["task"])}</td><td>{e(x["kind"])}</td></tr>' for x in p["events"])
    return f'''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ContractLab · Reliability Demo</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#0c141c;color:#e9f1f5;font:15px/1.55 system-ui}}main{{max-width:1200px;margin:auto;padding:28px 24px}}header{{display:flex;justify-content:space-between;align-items:start;gap:12px;flex-wrap:wrap}}h1{{font-size:clamp(26px,4vw,43px);margin:8px 0;letter-spacing:-.04em}}h2{{font-size:18px;margin:0 0 12px}}small,p{{color:#aab9c8}}.badge{{color:#8dcfd0;padding:8px;border:1px solid #31546d;border-radius:5px}}.stats{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:22px 0}}.panel,.metric{{background:#141f2a;border:1px solid #2b3d4d;border-radius:10px;padding:16px;min-width:0}}.metric strong{{display:block;font-size:30px}}.grid{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}}.scroll{{overflow:auto;max-height:420px}}table{{border-collapse:collapse;width:100%;white-space:nowrap;font:14px monospace}}td,th{{padding:9px;text-align:left;border-bottom:1px solid #293a47}}th{{color:#aab9c8}}li{{display:grid;grid-template-columns:42px 1fr;gap:3px 9px;border-bottom:1px solid #293a47;padding:8px 0}}li small{{grid-column:2;overflow-wrap:anywhere}}ul{{padding:0;list-style:none;margin:0}}li b,.verified{{color:#72e2b7}}.failed{{color:#ff9d8a}}.queued{{color:#e5c27c}}footer{{margin-top:12px}}@media(max-width:740px){{main{{padding:15px}}.grid{{grid-template-columns:1fr}}.metric{{padding:10px}}.metric strong{{font-size:23px}}.metric span{{font-size:12px}}.stats{{gap:5px}}}}</style><main><header><div><small>CONTRACTLAB / RELIABILITY CONTROL PLANE</small><h1>多智能体可靠协作 · 原型验收</h1><p>处理断线、重复执行与错误发布；所有状态来自实际本地测试。</p></div><div class="badge">OFFLINE FIXTURE · 真实受控进程</div></header><section class="stats"><div class="metric"><span>真实门禁验证</span><strong>{len(p["checks"])}/{len(p["checks"])}</strong></div><div class="metric"><span>不可变事件</span><strong>{len(p["events"])}</strong></div><div class="metric"><span>外部模型调用</span><strong>0</strong></div></section><section class="grid"><div class="panel"><h2>任务图与失败传播</h2><div class="scroll"><table><tr><th>任务</th><th>依赖</th><th>状态</th><th>阻断来源</th></tr>{rows}</table></div><h2 style="margin-top:20px">端到端实测</h2><ul>{checks}</ul></div><div class="panel"><h2>SQLite 事件回放</h2><div class="scroll"><table><tr><th>#</th><th>任务</th><th>状态</th></tr>{events}</table></div><h2 style="margin-top:20px">真实 CLI 能力边界</h2><p>Claude Code 2.1.358 / AGY 1.6.4 的本地帮助说明支持续接与 stream-json；未开启实际模型接入，未验证生产权限、模型服务幂等性或缓存收益。</p></div></section><footer><small>此演示没有外部模型参与、没有自动发布、没有生产沙盒。受控合成工作负载仅用来复现工程故障。不是市场采用证明。</small></footer></main></html>'''

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args()
    proof=run(args.out.resolve())
    (args.out/"proof.json").write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    (args.out/"dashboard.html").write_text(render(proof))
    print("CHECKS",len(proof["checks"]),"EVENTS",len(proof["events"]),"TASKS",proof["tasks"])
