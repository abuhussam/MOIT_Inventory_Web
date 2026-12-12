"""Reproducible tracked-source candidate archive; verify exact SHA and contents."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from zipfile import ZipFile


def run(*args):
    return subprocess.check_output(["git",*args])


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",default="release-package")
    a=p.parse_args()
    out=Path(a.output).resolve()
    out.mkdir(parents=True,exist_ok=True)
    sha=run("rev-parse","HEAD").decode().strip()
    if run("status","--porcelain","--untracked-files=no").strip():
        raise RuntimeError("Tracked tree must be clean")
    target=out/f"MOIT_ERP_v19.3_candidate_{sha[:12]}.zip"
    subprocess.run(["git","archive","--format=zip","--output",str(target),sha],check=True)
    tracked=set(run("ls-tree","-r","--name-only","-z",sha).decode().rstrip("\0").split("\0"))
    with ZipFile(target) as z:
        files={i.filename for i in z.infolist() if not i.is_dir()}
        if files!=tracked or z.testzip() is not None:
            raise RuntimeError("Archive and tracked source differ")
        for name in files:
            if Path(name).suffix.lower() in {".bak",".key",".pem",".pfx",".sqlite3"} or name in {"config.local.json","runtime_security_state.json","backup-policy.local.json",".env"}:
                raise RuntimeError("Sensitive runtime file in archive")
        required={"app/main.py","requirements.txt","setup_database.bat","upgrade_database.bat",
                  "acceptance/sql_lab.py","acceptance/run_sqlserver2014_lab.ps1","sql/029_PurchaseReturnExactCost.sql"}
        if not required<=files:
            raise RuntimeError("Required deployment files missing")
        # Compare every archived byte with the Git blob, not just a sentinel.
        tree=run("ls-tree","-r","-z",sha).decode().rstrip("\0").split("\0")
        entries=[]
        for record in tree:
            meta,name=record.split("\t",1)
            mode,kind,oid=meta.split()
            if kind!="blob" or mode not in ("100644","100755"):
                raise RuntimeError("Unsupported tracked entry "+name)
            entries.append((name,oid))
        # Single batched Git process, avoids one subprocess per source file.
        raw=subprocess.check_output(["git","cat-file","--batch"],input=("".join(oid+"\n" for _,oid in entries)).encode())
        offset=0
        manifest={}
        for name,oid in entries:
            end=raw.index(b"\n",offset)
            obj,kind,size=raw[offset:end].decode().split()
            size=int(size)
            start=end+1
            data=raw[start:start+size]
            if obj!=oid or kind!="blob" or len(data)!=size or raw[start+size:start+size+1]!=b"\n":
                raise RuntimeError("Git blob verification failed")
            if z.read(name)!=data:
                raise RuntimeError("Source bytes differ: "+name)
            manifest[name]=hashlib.sha256(data).hexdigest()
            offset=start+size+1
        if offset!=len(raw):
            raise RuntimeError("Unexpected git batch output")
    (out/"package-files.json").write_text(json.dumps({"sha":sha,"files":manifest},indent=2),encoding="utf-8")
    evidence={"sha":sha,"file":target.name,"sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"files":len(files),
              "status":"SOURCE_PACKAGE_VERIFIED","not":"Windows install or production certification"}
    (out/"package-evidence.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
    print(json.dumps(evidence))


if __name__=="__main__":
    main()
