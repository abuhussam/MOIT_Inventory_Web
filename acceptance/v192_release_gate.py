"""Generate candidate evidence from actual CI dependencies and tracked checkout. Never certify GoldMaster."""
import hashlib, json, os, subprocess
from pathlib import Path
from datetime import datetime, timezone
from package_verification import verify_tested_package

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'release-evidence'
OUT.mkdir(exist_ok=True)
def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)
sha=git('rev-parse','HEAD').decode().strip()
if sha!=os.environ['GITHUB_SHA']:
    raise RuntimeError('CI SHA mismatch')
needs=json.loads(os.environ['MOIT_CI_RESULTS'])
expected=('regression','sql2022','browser','invoice-dom','supply-chain')
if not isinstance(needs,dict):
    raise RuntimeError('Invalid CI dependency evidence')
missing=sorted(set(expected)-set(needs))
unexpected=sorted(set(needs)-set(expected))
results={name:(needs[name].get('result','missing') if isinstance(needs.get(name),dict) else 'missing') for name in expected}
ci_all_passed=not missing and not unexpected and all(v=='success' for v in results.values())
rows=[]
blocked_ext={'.bak','.mdf','.ldf','.pfx','.p12','.key','.pem','.sqlite','.sqlite3','.db'}
for name in sorted(filter(None,git('ls-files','-z').decode('utf8').split('\0'))):
    path=ROOT/name
    if path.is_symlink() or path.suffix.lower() in blocked_ext or path.name.lower() in {'.env','credentials.json','service-account.json'}:
        raise RuntimeError('Prohibited tracked path: '+name)
    data=path.read_bytes()
    rows.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
def write(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
write('RELEASE_MANIFEST.json',{'source_sha':sha,'run_id':os.environ['GITHUB_RUN_ID'],'created_utc':datetime.now(timezone.utc).isoformat(),'scope':'tracked source only; not installer or history secret scan','files':rows})
write('TEST_RESULTS.json',{'source_sha':sha,'run_id':os.environ['GITHUB_RUN_ID'],'ci_jobs':results,'scope':'CI job results only; case-level evidence remains in job artifacts'})
package_result=None
package_error=None
# Upstream SQL job is required to produce package bytes. Missing/corrupt or
# wrong-SHA artifacts must fail this job even when all dependency statuses pass.
if ci_all_passed:
    try:
        package_result=verify_tested_package(ROOT/"sql-tested-package",sha,{r["path"]:r["sha256"] for r in rows})
    except Exception as exc:
        package_error=f"{type(exc).__name__}: {exc}"
release_gate_passed=ci_all_passed and package_result is not None
write("PACKAGE_VERIFICATION.json",package_result or {"status":"FAIL" if ci_all_passed else "NOT_RUN","error":package_error})
blockers=['SQL Server 2014 Express actual Windows lab evidence on exact SHA not available in this Linux workflow',
          'Complete findings closure, screen/control matrix, true browser zoom and accessibility audit not verified',
          'Matched baseline performance, full journey metrics and full user isolation/draft acceptance not verified',
          'Candidate source ZIP tested on isolated SQL2022; actual Windows install/upgrade/rollback delivery not certified',
          'Historical accounting copy reconciliation and complete financial/browser precision inventory not certified',
          'Durable audit queue is operator-run; no production scheduled worker certification']
# A missing, failed, skipped, cancelled or unexpected mandatory dependency
# is a failed CI gate, not a certified candidate. Keep the diagnostic evidence.
verdict='RC_WITH_BLOCKERS' if release_gate_passed else 'NO_GO'
decision={'source_sha':sha,'run_id':os.environ['GITHUB_RUN_ID'],'verdict':verdict,
          'ci_all_passed':ci_all_passed,'release_gate_passed':release_gate_passed,'package_verification':package_result,'package_error':package_error,'mandatory_blockers':blockers,
          'missing_jobs':missing,'unexpected_jobs':unexpected,
          'ci_jobs':results,'main_merge_authorized':False,
          'production_deployment_authorized':False,'pilot_approved':False,'goldmaster_approved':False}
if os.environ.get('GITHUB_REF') in ('refs/heads/feature/v20.0-commercial-reliability','refs/heads/feature/v20-sovereign-financial-experience-turbocore'):
    # These CI jobs are partial evidence only. Do not promote any full G gate
    # on their success; external and case-level evidence remains mandatory.
    outstanding={
        'G0':'Exact candidate package/complete finding and baseline evidence',
        'G1':'Complete party/asset/GL historical reconciliation and recovery',
        'G2':'Complete POS end-to-end, isolation, real hardware and performance',
        'G3':'SQL040 populated restore/UI, SQL039/FEFO and native SQL2014',
        'G4':'Runtime critical action matrix, branch/store ACL, zoom and PWA',
        'G5':'Native Windows installation/upgrade/rollback and SQL2014 Express',
        'G6':'Full C01-C16, sustained load, historical audit and commercial pilot'}
    gates=[{'id':key,'status':'BLOCKED','blockers':[reason],
            'evidence':[],'source_sha':sha} for key,reason in outstanding.items()]
    decision['gates']=gates
    if os.environ.get('GITHUB_REF')=='refs/heads/feature/v20-sovereign-financial-experience-turbocore':
        remaining = ['Full source/runtime inventory and baseline evidence','All-screen visual and interaction review',
            'Complete KPI dictionary, independent scope/drilldown/export parity','Full workspace and PWA lifecycle acceptance',
            'Native POS hardware and complete commercial journeys','Financial/stock historical reconciliation and SQL040 evidence',
            'Native SQL2014 actual plans and resource measurements','Complete record ACL, security and recovery checks',
            'Full E-A01–E-A96 case-level matrix and evidence','Windows/SQL2014/hardware/pilot/package certification']
        decision['sovereign_gates']=[{'id':f'E{i}','status':'BLOCKED','source_sha':sha,
            'blockers':[reason],'evidence':[]} for i,reason in enumerate(remaining)]
        decision['productionReady']=False
        decision['sovereign_verdict']='IMPLEMENTED_WITH_BLOCKERS' if release_gate_passed else 'NO_GO'
    decision['package_sha256']=package_result['sha256'] if package_result else None
    write('PROGRESS_STATE.json',{'source_sha':sha,'run_id':os.environ['GITHUB_RUN_ID'],
          'verdict':verdict,'ci_jobs':results,'gates':gates,
          'next_action':'Review actual failing jobs first; otherwise close documented G1-G6 blockers.',
          'scope':'CI checkpoint only; tracked-source and case-level evidence are separate',
          'main_merge_authorized':False,'production_deployment_authorized':False})
write('RELEASE_DECISION.json',decision)
print(verdict,results)
if not release_gate_passed:
    raise SystemExit(1)
