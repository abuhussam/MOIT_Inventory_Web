"""Cross-check actual SQL-tested package against the exact tracked CI checkout."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_tested_package(directory,source_sha,tracked):
    root=Path(directory)
    info=json.loads((root/"release-package/package-evidence.json").read_text(encoding="utf8"))
    manifest=json.loads((root/"release-package/package-files.json").read_text(encoding="utf8"))
    source=(root/"sql-evidence/source-sha.txt").read_text(encoding="utf8").strip()
    sql_info=json.loads((root/"sql-evidence/package-evidence.json").read_text(encoding="utf8"))
    if info!=sql_info or source!=source_sha or info.get("sha")!=source_sha or manifest.get("sha")!=source_sha:
        raise ValueError("SQL-tested package source mismatch")
    if info.get("status")!="SOURCE_PACKAGE_VERIFIED":
        raise ValueError("missing successful package evidence")
    expected_name=f"MOIT_ERP_v19.3_candidate_{source_sha[:12]}.zip"
    if info.get("file")!=expected_name:
        raise ValueError("unexpected package filename")
    if manifest.get("files")!=tracked or info.get("files")!=len(tracked):
        raise ValueError("package manifest differs from tracked checkout")
    package=root/"release-package"/expected_name
    actual=digest(package.read_bytes())
    if actual!=info.get("sha256"):
        raise ValueError("package SHA256 mismatch")
    with ZipFile(package) as z:
        names=[item.filename for item in z.infolist() if not item.is_dir()]
        if len(names)!=len(set(names)) or set(names)!=set(tracked) or z.testzip() is not None:
            raise ValueError("package file set, duplicate or CRC mismatch")
        for name,expected in tracked.items():
            if digest(z.read(name))!=expected:
                raise ValueError("package file SHA256 mismatch: "+name)
    return {"status":"SQL_TESTED_PACKAGE_VERIFIED","sha":source_sha,"sha256":actual,"files":len(tracked),"file":expected_name}
