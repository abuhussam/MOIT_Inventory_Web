"""Current tracked tree integrity evidence; NOT a history secret scan or release package."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

root=Path(__file__).resolve().parents[3]
out=root/"supply-chain-evidence"
out.mkdir(exist_ok=True)
sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
assert not os.environ.get("GITHUB_SHA") or sha==os.environ["GITHUB_SHA"]
names=subprocess.check_output(["git","ls-files","-z"],cwd=root).decode("utf-8").split("\0")
rows=[]
blocked=[]
for name in sorted(filter(None,names)):
    path=root/name
    if path.suffix.lower() in {".bak",".mdf",".ldf",".pfx",".p12",".key",".pem",".sqlite",".sqlite3",".db"} or path.name.lower() in {".env","credentials.json","service-account.json"}:
        blocked.append(name)
    if path.is_symlink():
        raise RuntimeError("Unexpected tracked symbolic link: "+name)
    data=path.read_bytes()
    rows.append({"path":name,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()})
(out/"source-manifest.json").write_text(json.dumps({"source_sha":sha,"scope":"tracked tree; not history or content secret scan",
    "files":rows,"prohibited_path_matches":blocked},ensure_ascii=False,indent=2),encoding="utf-8")
assert not blocked,"Prohibited tracked file paths: "+str(blocked)
print("PASS tracked source manifest",sha,len(rows),"files")
