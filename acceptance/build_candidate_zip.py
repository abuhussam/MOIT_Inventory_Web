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
            if Path(name).suffix.lower() in {".bak",".key",".pem",".pfx",".sqlite3"} or name in {"config.local.json","runtime_security_state.json",".env"}:
                raise RuntimeError("Sensitive runtime file in archive")
        required={"app/main.py","requirements.txt","setup_database.bat","upgrade_database.bat",
                  "acceptance/sql_lab.py","acceptance/run_sqlserver2014_lab.ps1","sql/029_PurchaseReturnExactCost.sql"}
        if not required<=files:
            raise RuntimeError("Required deployment files missing")
        if z.read("app/main.py")!=run("show",sha+":app/main.py"):
            raise RuntimeError("Source bytes differ")
    evidence={"sha":sha,"file":target.name,"sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"files":len(files),
              "status":"SOURCE_PACKAGE_VERIFIED","not":"Windows install or production certification"}
    (out/"package-evidence.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
    print(json.dumps(evidence))


if __name__=="__main__":
    main()
