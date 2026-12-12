"""Strict package integrity, mismatch and tamper negative tests."""
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from acceptance.package_verification import verify_tested_package,digest


class TestTestedPackage(unittest.TestCase):
    def test_exact_package_only(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            pkg=root/"release-package"
            ev=root/"sql-evidence"
            pkg.mkdir();ev.mkdir()
            sha="a"*40
            name=f"MOIT_ERP_v19.3_candidate_{sha[:12]}.zip"
            path=pkg/name
            with ZipFile(path,"w") as z:z.writestr("app/main.py",b"source")
            tracked={"app/main.py":digest(b"source")}
            info={"sha":sha,"file":name,"sha256":digest(path.read_bytes()),"files":1,"status":"SOURCE_PACKAGE_VERIFIED"}
            for directory in (pkg,ev):
                (directory/"package-evidence.json").write_text(json.dumps(info),encoding="utf8")
            (pkg/"package-files.json").write_text(json.dumps({"sha":sha,"files":tracked}),encoding="utf8")
            (ev/"source-sha.txt").write_text(sha,encoding="utf8")
            self.assertEqual(verify_tested_package(root,sha,tracked)["sha256"],info["sha256"])
            with self.assertRaises(ValueError):verify_tested_package(root,"b"*40,tracked)
            with self.assertRaises(ValueError):verify_tested_package(root,sha,{"app/main.py":digest(b"wrong")})
            with ZipFile(path,"w") as z:z.writestr("app/main.py",b"tampered")
            with self.assertRaises(ValueError):verify_tested_package(root,sha,tracked)
            # Even an updated package hash cannot conceal a modified source file.
            info["sha256"]=digest(path.read_bytes())
            for directory in (pkg,ev):
                (directory/"package-evidence.json").write_text(json.dumps(info),encoding="utf8")
            with self.assertRaises(ValueError):verify_tested_package(root,sha,tracked)
