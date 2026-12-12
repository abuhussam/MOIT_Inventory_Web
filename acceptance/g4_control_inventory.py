"""Read-only source inventory for G4. This is a review queue, never a certification.
Each discovered action has a stable source location and an explicit unverified status.
Dynamic JS, helper/dependency authorization and SQL effects require manual + runtime evidence.
"""
import ast
import csv
import json
import re
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
HTTP={"get","post","put","patch","delete","head","options","api_route"}
ACTIONS={"post","put","patch","delete"}
SENSITIVE=re.compile(r"print|export|download|attachment|file|backup|restore|permission|search|audit|report|ledger",re.I)

def literal(node):
    return node.value if isinstance(node,ast.Constant) and isinstance(node.value,str) else None

def call_name(node):
    if isinstance(node,ast.Name):return node.id
    if isinstance(node,ast.Attribute):return node.attr
    return ""

def scan_routes():
    rows=[]
    for path in sorted((ROOT/"app").glob("*.py")):
        source=path.read_text(encoding="utf-8")
        tree=ast.parse(source)
        prefixes={}
        for n in ast.walk(tree):
            if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and call_name(n.value.func)=="APIRouter":
                prefix=next((literal(k.value) for k in n.value.keywords if k.arg=="prefix"),"")
                for t in n.targets:
                    if isinstance(t,ast.Name):prefixes[t.id]=prefix
        for n in ast.walk(tree):
            if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
            for d in n.decorator_list:
                if not isinstance(d,ast.Call) or not isinstance(d.func,ast.Attribute) or d.func.attr not in HTTP or not d.args:continue
                route=literal(d.args[0])
                if route is None or not route.startswith("/"):continue
                router=call_name(d.func.value)
                if router!="app" and router not in prefixes:continue
                full=(prefixes.get(router) or "")+route
                source_args=ast.get_source_segment(source,n.args) or ast.unparse(n.args)
                auth="get_current_session" in source_args
                guards=[]
                for call in ast.walk(n):
                    if not isinstance(call,ast.Call):continue
                    name=call_name(call.func)
                    if name in {"enforce_permission","has_permission","_enforce_lookup_perm","guard_user_admin"} or "permission" in name.lower():
                        guards.append(name+"("+",".join(literal(arg) or "<dynamic>" for arg in call.args[1:])+")")
                method=d.func.attr.upper()
                critical=method.lower() in ACTIONS or bool(SENSITIVE.search(full))
                rows.append(dict(method=method,path=full,handler=n.name,source=str(path.relative_to(ROOT)),line=n.lineno,
                    session_dependency="PRESENT" if auth else "REVIEW",
                    direct_guards=" | ".join(sorted(set(guards))) or "REVIEW_HELPER_OR_PUBLIC",
                    critical_candidate=critical,status="UNVERIFIED",evidence=""))
    return sorted(rows,key=lambda r:(r["path"],r["method"],r["source"],r["line"]))

def scan_controls():
    # Lexical candidates, not parsed/rendered DOM; template expressions are preserved as unresolved.
    pattern=re.compile(r"<(?P<tag>button|input|select|textarea|form|a)\b[^>]*",re.I)
    attr=re.compile(r"""(?:\bid|\bname|\bdata-action|\bdata-go)\s*=\s*["']([^"']+)["']""",re.I)
    rows=[]
    for path in sorted((ROOT/"static").rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".js",".html"}:continue
        if path.name.endswith(".min.js") or "vendor" in path.parts:continue
        source=path.read_text(encoding="utf-8")
        for m in pattern.finditer(source):
            if m.group("tag").lower()=="a" and "href" not in m.group():continue
            values=attr.findall(m.group())
            rows.append(dict(source=str(path.relative_to(ROOT)),line=source.count("\n",0,m.start())+1,
                kind=m.group("tag").lower(),identifiers=" | ".join(values)[:300],
                binding="REVIEW_RUNTIME",status="UNVERIFIED",evidence=""))
    return rows

def scan_screens():
    tree=ast.parse((ROOT/"app/permissions.py").read_text(encoding="utf-8"))
    rows=[]
    for n in ast.walk(tree):
        if isinstance(n,ast.Call) and call_name(n.func)=="ScreenDefinition" and len(n.args)>=5:
            name,title=literal(n.args[0]),literal(n.args[1])
            if name and title:rows.append(dict(screen=name,title=title,status="UNVERIFIED",evidence=""))
    return rows

def write_csv(path,rows):
    if not rows:raise RuntimeError("empty inventory "+path.name)
    with path.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def run():
    out=ROOT/"g4-inventory-evidence"
    out.mkdir(exist_ok=True)
    routes,controls,screens=scan_routes(),scan_controls(),scan_screens()
    assert any(r["path"]=="/api/auth/login" and r["method"]=="POST" for r in routes)
    assert any(r["path"]=="/api/master/users/{user_id}/permissions" and r["method"]=="PUT" for r in routes)
    assert len({r["screen"] for r in screens})==len(screens) and len(screens)>20
    for name,rows in (("routes",routes),("controls",controls),("screens",screens)):
        write_csv(out/(name+".csv"),rows)
    summary={"source_sha":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        "routes":len(routes),"critical_route_candidates":sum(r["critical_candidate"] for r in routes),
        "session_dependency_review":sum(r["session_dependency"]=="REVIEW" for r in routes),
        "direct_guard_review":sum(r["direct_guards"]=="REVIEW_HELPER_OR_PUBLIC" for r in routes),
        "lexical_controls":len(controls),"screen_definitions":len(screens),
        "status":"INVENTORY_ONLY","verified_actions":0,
        "limitations":["Static source candidates only; not complete runtime DOM inventory.",
            "Route dependencies/helpers, dynamic registration, permission/SQL effects require verification.",
            "No authorization or accessibility PASS inferred from source inventory."]}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=="__main__":
    run()
