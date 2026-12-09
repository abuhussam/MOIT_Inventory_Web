"""Generate candidate evidence from actual CI dependencies and tracked checkout. Never certify GoldMaster."""
import hashlib, json, os, subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'release-evidence'
OUT.mkdir(exist_ok=True)
def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)
sha=git('rev-parse','HEAD').decode().strip()
assert sha==os.environ['GITHUB_SHA'], 'CI SHA mismatch'
needs=json.loads(os.environ['MOIT_CI_RESULTS'])
expected=('regression','sql2022','browser','invoice-dom','supply-chain')
assert set(needs)==set(expected), 'CI job inventory mismatch'
results={name:needs[name]['result'] for name in expected}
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
blockers=['SQL Server 2014 Express actual Windows lab evidence on exact SHA not available in this Linux workflow',
          'Complete findings closure, screen/control matrix, true browser zoom and accessibility audit not verified',
          'Matched baseline performance, full journey metrics and full user isolation/draft acceptance not verified',
          'Candidate source ZIP tested on isolated SQL2022; actual Windows install/upgrade/rollback delivery not certified',
          'Historical accounting copy reconciliation and complete financial/browser precision inventory not certified',
          'Durable audit queue is operator-run; no production scheduled worker certification']
verdict='NO_GO' if any(v=='failure' for v in results.values()) else 'RC_WITH_BLOCKERS'
write('RELEASE_DECISION.json',{'source_sha':sha,'verdict':verdict,'ci_all_passed':all(v=='success' for v in results.values()),'mandatory_blockers':blockers,'main_merge_authorized':False})
print(verdict,results)
# A failed/skipped/cancelled mandatory job must not produce a green candidate gate.
if not all(v=='success' for v in results.values()):
    raise SystemExit(1)
