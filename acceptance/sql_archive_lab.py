"""Real SQL archive and audit authorization laboratory; synthetic data only."""
import argparse
import base64
import secrets
import sys
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from acceptance.lab_settings import lab_config, verify_engine
from app.config import SecurityStateStore
from app.db_bootstrap import ensure_database_initialized
from app.provision_admin import provision


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def exercise(app, password):
    from fastapi.testclient import TestClient
    marker = "ACL-LAB-" + uuid4().hex
    raw = b"synthetic archive fixture"
    with TestClient(app) as admin, TestClient(app) as reader:
        def call(client, method, path, status=200, **kwargs):
            r = client.request(method, path, **kwargs)
            require(r.status_code == status, f"{method} {path}: expected {status}, got {r.status_code}")
            return r
        def item(method, path, body):
            return call(admin, method, path, json=body).json()["item"]
        call(admin, "POST", "/api/auth/login", json={"username":"admin","password":password})
        uname = "labreader_" + uuid4().hex[:8]
        reader_password = secrets.token_urlsafe(24)
        uid = item("POST","/api/master/users",dict(username=uname,full_name="Synthetic reader",is_active=True,password=reader_password))["user_id"]
        permissions = [dict(screen_name=s,can_view=True,can_add=True,can_edit=True,can_delete=True,can_print=True) for s in ("Archive","ArchiveReports")]
        def set_permissions(extra=()):
            call(admin,"PUT",f"/api/master/users/{uid}/permissions",json={"permissions":permissions+list(extra)})
        set_permissions()
        folder = item("POST","/api/archive/folders",dict(folder_name=marker))["folder_id"]
        child = item("POST","/api/archive/folders",dict(folder_name=marker+"-child",parent_folder_id=folder))["folder_id"]
        body = dict(title=marker,folder_id=child,file_name="fixture.txt",content_base64=base64.b64encode(raw).decode())
        first = item("POST","/api/archive/documents",body)
        second = item("POST","/api/archive/documents",dict(body,title=marker+"-second"))
        secret = item("POST","/api/archive/documents",dict(body,title=marker+"-secret",confidentiality="سري"))
        require(len({d["document_no"] for d in (first,second,secret)})==3,"unique document numbers")
        allow = item("POST","/api/archive/security-groups",dict(group_name=marker+"-allow"))["group_id"]
        deny = item("POST","/api/archive/security-groups",dict(group_name=marker+"-deny"))["group_id"]
        aid = call(admin,"GET","/api/auth/me").json()["user"]["user_id"]
        for group,user in ((allow,aid),(allow,uid),(deny,uid)):
            call(admin,"POST",f"/api/archive/security-groups/{group}/members",json={"user_id":user})
        for group,flag in ((allow,True),(deny,False)):
            call(admin,"POST",f"/api/archive/folders/{folder}/permissions",json=dict(group_id=group,can_view=flag,can_upload=flag,can_delete=flag))
        call(reader,"POST","/api/auth/login",json=dict(username=uname,password=reader_password))
        def visible(client):
            return call(client,"GET","/api/archive/documents",params=dict(search=marker,page=1,page_size=1)).json()
        def counts():
            if app.state.settings.mode=="demo":
                return sum(r["document_id"] in {first["document_id"],second["document_id"],secret["document_id"]} for r in app.state.store.archive_audit)
            with app.state.store._connect() as db:
                return int(db.cursor().execute("SELECT COUNT(*) FROM dbo.ArchiveDocumentAudit WHERE DocumentId IN (?,?,?)",(first["document_id"],second["document_id"],secret["document_id"])).fetchone()[0])
        before=counts()
        require(visible(reader)["total_count"]==0,"denied count")
        require(not any(f["folder_id"] in (folder,child) for f in call(reader,"GET","/api/archive/folders").json()["items"]),"denied folder hierarchy")
        for scope in ("archive","all"):
            require(not call(reader,"GET","/api/search/instant",params=dict(q=marker,scope=scope)).json()["items"],"denied search "+scope)
        denied_report=call(reader,"GET","/api/archive/reports").json()
        # The lab can contain other legitimately visible documents (e.g. Demo
        # seeds). Compare the independent change in scope, not an assumed global 0.
        denied_ids={first["document_id"],second["document_id"],secret["document_id"]}
        denied_count=denied_report["stats"]["total_documents"]
        require(denied_count==call(reader,"GET","/api/archive/documents").json()["total_count"],"denied report/list count")
        require(not any(row.get("document_id") in denied_ids for key in ("protected_list","audit_log") for row in denied_report[key]),"denied report metadata")
        require(not any(marker in row["label"] for row in denied_report["by_folder"]),"denied folder report metadata")
        call(reader,"GET",f"/api/archive/files/{first['file_id']}",403)
        call(reader,"POST",f"/api/archive/files/{first['file_id']}/unlock",403,json={"password":""})
        call(reader,"POST",f"/api/archive/folders/{child}/unlock",403,json={"password":""})
        call(reader,"POST","/api/archive/documents",403,json=dict(body,title=marker+"-denied"))
        call(reader,"POST","/api/archive/folders",403,json=dict(folder_name=marker+"-denied",parent_folder_id=child))
        call(reader,"PUT",f"/api/archive/documents/{first['document_id']}/move",403,json={"folder_id":folder})
        call(reader,"PUT",f"/api/archive/documents/{first['document_id']}/password",403,json={"password":None})
        call(reader,"PUT",f"/api/archive/folders/{child}/password",403,json={"password":None})
        call(reader,"DELETE",f"/api/archive/documents/{first['document_id']}",403)
        require(counts()==before,"denied operation wrote document audit")
        unpaged=call(reader,"GET","/api/archive/documents",params={"search":marker}).json()
        require(unpaged["total_count"]==0 and not unpaged["items"],"denied unpaged count")
        require(visible(admin)["total_count"]==3,"denied archive writes did not create or delete documents")
        require(visible(admin)["total_count"]==3,"admin authorized count")
        call(admin,"DELETE",f"/api/archive/security-groups/{deny}/members/{uid}")
        require(visible(reader)["total_count"]==2,"membership refresh and secret excluded")
        for scope in ("archive","all"):
            hits=call(reader,"GET","/api/search/instant",params=dict(q=marker,scope=scope,limit=50)).json()["items"]
            require({h["id"] for h in hits if h["type"]=="archive"}=={first["document_id"],second["document_id"]},"authorized search exact identities "+scope)
        allowed_report=call(reader,"GET","/api/archive/reports").json()
        require(allowed_report["stats"]["total_documents"]==denied_count+2,"authorized report count increases only by the two newly visible documents")
        require(all(row.get("document_id")!=secret["document_id"] for row in allowed_report["audit_log"]),"secret audit metadata excluded")
        page2=call(reader,"GET","/api/archive/documents",params=dict(search=marker,page=2,page_size=1)).json()
        require(page2["items"][0]["document_id"]!=visible(reader)["items"][0]["document_id"],"distinct authorized pages")
        r=call(reader,"GET",f"/api/archive/files/{first['file_id']}")
        require(r.content==raw and "no-store" in r.headers.get("cache-control",""),"authorized file bytes and cache policy")
        require(counts()==before+1,"file open audit")
        call(reader,"GET",f"/api/archive/files/{secret['file_id']}",403)
        call(reader,"POST",f"/api/archive/files/{secret['file_id']}/unlock",403,json={"password":""})
        call(reader,"PUT",f"/api/archive/documents/{secret['document_id']}/move",403,json={"folder_id":folder})
        call(reader,"PUT",f"/api/archive/documents/{secret['document_id']}/password",403,json={"password":None})
        call(reader,"POST","/api/archive/documents",403,json=dict(body,title=marker+"-denied-secret",confidentiality="سري"))
        call(reader,"DELETE",f"/api/archive/documents/{secret['document_id']}",403)
        call(reader,"GET","/api/audit/logs",403)
        set_permissions([dict(screen_name="AuditLog",can_view=True)])
        call(reader,"GET","/api/audit/logs")
        call(reader,"GET","/api/audit/export/excel",403)
        call(admin,"DELETE",f"/api/archive/documents/{secret['document_id']}")
        require(visible(admin)["total_count"]==2,"authorized secret deletion")
        # The observed regression was an intermittent 42S02/208 after deletion.
        # Exercise actual paged and unpaged paths repeatedly across both actors.
        expected_ids={first["document_id"],second["document_id"]}
        for client in (admin,reader):
            baseline=call(client,"GET","/api/archive/documents",params={"search":marker}).json()
            require({r["document_id"] for r in baseline["items"]}==expected_ids,
                    "unpaged exact identity parity after deletion")
        for _ in range(12):
            for client in (admin,reader):
                a=visible(client)
                b=call(client,"GET","/api/archive/documents",params=dict(search=marker,page=99,page_size=1)).json()
                require(a["total_count"]==b["total_count"]==2 and b["page"]==2,
                        "stable authorized page count and clamping")
                require({a["items"][0]["document_id"],b["items"][0]["document_id"]}==expected_ids,
                        "stable authorized page identities after deletion")
        empty=call(reader,"GET","/api/archive/documents",params=dict(search=marker+"-missing",page=99,page_size=1)).json()
        require(empty["total_count"]==0 and empty["page"]==1 and empty["items"]==[],
                "authorized empty page is not an internal failure")
        print("PASS repeated archive page/ACL parity after soft delete",flush=True)
        if app.state.settings.mode=="sqlserver":
            with app.state.store._connect() as db:
                cur=db.cursor()
                require(cur.execute("SELECT IsDeleted FROM dbo.ArchiveDocuments WHERE DocumentId=?",secret["document_id"]).fetchone()[0]==1,"independent soft deletion")
                require(cur.execute("SELECT COUNT(*) FROM dbo.ArchiveDocumentAudit WHERE DocumentId=? AND ActionType=N'DELETED'",secret["document_id"]).fetchone()[0]==1,"atomic deletion audit")
        print("PASS archive ACL inherited deny, membership refresh, pagination visibility, search, attachment bytes, secret deletion and audit RBAC",flush=True)
        if app.state.settings.mode=="sqlserver":
            # Real SQL legacy hash migration and independent app instances sharing
            # the isolated security state. Never use a production account.
            from app.security import create_user_password_hash, verify_user_password
            from app.main import create_app
            legacy_password=secrets.token_urlsafe(24)
            legacy_hash,legacy_salt=create_user_password_hash(legacy_password,modern=False)
            legacy_name="legacy_"+uuid4().hex[:8]
            legacy_id=item("POST","/api/master/users",dict(username=legacy_name,full_name="Synthetic legacy account",is_active=True,password=legacy_password))["user_id"]
            require(app.state.store.update_user_password(legacy_id,legacy_hash,legacy_salt),"legacy fixture stored")
            peer=create_app(settings=app.state.settings,security_state=SecurityStateStore(app.state.security_state.state_path))
            with TestClient(app) as first_session, TestClient(peer) as second_session, TestClient(peer) as probe:
                login=call(first_session,"POST","/api/auth/login",json={"username":legacy_name,"password":legacy_password}).json()
                require(login["upgraded_legacy_password"] is True,"legacy upgraded on SQL login")
                with app.state.store._connect() as db:
                    stored=db.cursor().execute("SELECT PasswordHash,PasswordSalt FROM dbo.Users WHERE UserId=?",legacy_id).fetchone()
                    require(stored[0]!=legacy_hash and verify_user_password(legacy_password,stored[0],stored[1])==(True,False),"independent modern credential verification")
                login2=call(second_session,"POST","/api/auth/login",json={"username":legacy_name,"password":legacy_password}).json()
                require(login2["upgraded_legacy_password"] is False,"already-modern login")
                cookie=app.state.settings.cookie_name
                token1=first_session.cookies.get(cookie)
                token2=second_session.cookies.get(cookie)
                require(token1 and token2 and token1!=token2,"independent sessions")
                call(first_session,"POST","/api/auth/logout")
                call(probe,"GET","/api/auth/me",401,headers={"Authorization":"Bearer "+token1})
                call(second_session,"GET","/api/auth/me")
                new_password=secrets.token_urlsafe(24)
                call(second_session,"POST","/api/auth/change-password",json={"current_password":legacy_password,"new_password":new_password})
                call(probe,"GET","/api/auth/me",401,headers={"Authorization":"Bearer "+token2})
                call(second_session,"GET","/api/auth/me")
                call(admin,"PUT",f"/api/master/users/{legacy_id}",json={"username":legacy_name,"full_name":"Synthetic disabled account","is_active":False})
                call(second_session,"GET","/api/auth/me",401)
            print("PASS SQL V191 AUTH legacy upgrade, independent app session revocation, password rotation and disabled account",flush=True)


def run(server):
    import pyodbc
    cfg=lab_config(server,"ERP_P23_LAB_"+uuid4().hex[:12])
    with closing(pyodbc.connect(replace(cfg.sql,database="master").build_connection_string(),autocommit=True)) as conn:
        verify_engine(conn)
    ensure_database_initialized(cfg,install=True)
    password=secrets.token_urlsafe(24)
    provision(cfg,password)
    from app.main import create_app
    with tempfile.TemporaryDirectory() as td:
        app=create_app(settings=cfg,security_state=SecurityStateStore(Path(td)/"state.json"))
        require(app.state.schema_ready,"archive SQL schema")
        with app.state.store._connect() as conn:
            verify_engine(conn,database=True)
        # Capture the actual exception hidden by the safe public HTTP 500.
        # Diagnostics are restricted to this synthetic lab; do not print SQL,
        # connection strings, parameters, documents, credentials or tokens.
        import re
        import traceback
        from unittest.mock import patch
        from app import routes_archive
        original_map = routes_archive._map_archive_err
        def diagnostic(exc):
            result = original_map(exc)
            if result.status_code == 500:
                frames = [(Path(x.filename).name, x.name, x.lineno)
                          for x in traceback.extract_tb(exc.__traceback__)]
                state = str(exc.args[0]) if isinstance(exc, pyodbc.Error) and exc.args else ""
                state = state if re.fullmatch(r"[0-9A-Z]{5}", state) else None
                codes = re.findall(r"\((-?\d{1,10})\)", str(exc)) if isinstance(exc, pyodbc.Error) else []
                # Name only a known schema object if the driver identifies it;
                # never print the raw driver message.
                names=("#ArchivePageFolders","dbo.ArchiveDocuments","dbo.ArchiveDocumentPermissions",
                       "dbo.ArchiveFolders","dbo.ArchiveDocumentFiles","AllowedFolders")
                objects=[name for name in names if name.casefold() in str(exc).casefold()]
                print("ARCHIVE_LAB_INTERNAL_ERROR", dict(error_type=type(exc).__name__,
                      sqlstate=state, native_codes=codes, known_objects=objects, frames=frames), flush=True)
            return result
        with patch.object(routes_archive, "_map_archive_err", diagnostic):
            exercise(app,password)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--server",required=True)
    run(parser.parse_args().server)
