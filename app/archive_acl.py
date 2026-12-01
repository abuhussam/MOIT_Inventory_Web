"""Server-side record authorization. No attachment contents enter the ACL snapshot."""
from __future__ import annotations

from collections import defaultdict
from .db import DemoDataStore
from .permissions import has_permission

ACTIONS = ('folder', 'view', 'open', 'add', 'edit', 'delete', 'print', 'grant', 'subfolder')
READ = {'folder', 'view', 'open', 'print'}


def _bits(actions, values):
    return {a for a, v in zip(actions, values) if v}


class ArchiveACL:
    """An explicit principal; default module RBAC on entirely unconfigured paths.

    Configured/inherited rules require an applicable grant; explicit denial wins.
    No owner or administrative override of a folder denial or secrecy requirement.
    """
    def __init__(self, store, actor_id, conn=None, *, folders_only=False):
        self.actor = int(actor_id)
        self.permissions = {} if folders_only and conn is not None else store.get_user_permissions(self.actor)
        self.principals = {('USER', self.actor)}
        self.folders = {}
        self.documents = {}
        self.files = {}
        self.rules = defaultdict(list)
        self.doc_rules = defaultdict(list)
        if isinstance(store, DemoDataStore):
            self._demo(store)
        elif conn is not None:
            self._sql(conn, folders_only=folders_only)
        else:
            with store._connect() as owned:
                self._sql(owned)

    def _demo(self, s):
        self.folders = {f['folder_id']: (f['parent_folder_id'], int(f.get('confidentiality_level', 0)))
                        for f in s.archive_folders if not f['is_deleted']}
        self.documents = {d['document_id']: (d['folder_id'], d.get('owner_user_id'),
                           2 if d.get('confidentiality') in ('سري', 'سري للغاية') else 0)
                          for d in s.archive_documents if not d['is_deleted']}
        self.files = {f['file_id']: f['document_id'] for f in s.archive_files}
        active = {g['group_id'] for g in s.archive_groups if g['is_active']}
        self.principals.update(('GROUP', g['group_id']) for g in s.archive_group_users
                               if g['user_id'] == self.actor and g['group_id'] in active)
        for r in s.archive_folder_group_perms:
            allow = set()
            if r['can_view']:
                allow |= READ
            if r['can_upload']:
                allow |= {'add', 'edit', 'subfolder'}
            if r['can_delete']:
                allow.add('delete')
            self.rules[r['folder_id']].append((('GROUP', r['group_id']), True, allow, set(ACTIONS) - allow))
        for r in getattr(s, 'archive_document_perms', []):
            self.doc_rules[r['document_id']].append((r['user_id'], _bits(('view','edit','delete'),
                 (r['can_view'],r['can_edit'],r['can_delete']))))

    def _sql(self, conn, *, folders_only=False):
        c = conn.cursor()
        if folders_only:
            # Page authorization and data use the same SQL transaction and locks.
            c.execute('SELECT ScreenName,CanView,CanAdd,CanEdit,CanDelete,CanPrint FROM dbo.UserPermissions WITH (HOLDLOCK) WHERE UserId=?;', (self.actor,))
            self.permissions = {str(r[0]): dict(zip(('can_view','can_add','can_edit','can_delete','can_print'),map(bool,r[1:]))) for r in c.fetchall()}

        c.execute('SELECT FolderId, ParentFolderId, ConfidentialityLevel FROM dbo.ArchiveFolders WITH (HOLDLOCK) WHERE IsDeleted=0;')
        self.folders = {int(r[0]): (int(r[1]) if r[1] is not None else None, int(r[2] or 0)) for r in c.fetchall()}
        if not folders_only:
            c.execute('SELECT DocumentId, FolderId, OwnerUserId, ConfidentialityLevel FROM dbo.ArchiveDocuments WITH (HOLDLOCK) WHERE IsDeleted=0;')
            self.documents = {int(r[0]): (int(r[1]) if r[1] is not None else None, int(r[2]), int(r[3] or 0)) for r in c.fetchall()}
            c.execute('SELECT FileId, DocumentId FROM dbo.ArchiveDocumentFiles WITH (HOLDLOCK);')
            self.files = {int(r[0]): int(r[1]) for r in c.fetchall()}
        c.execute('SELECT M.GroupId FROM dbo.ArchiveSecurityGroupUsers M WITH (HOLDLOCK) JOIN dbo.ArchiveSecurityGroups G WITH (HOLDLOCK) ON G.GroupId=M.GroupId WHERE M.UserId=? AND G.IsActive=1;', (self.actor,))
        self.principals.update(('GROUP', int(r[0])) for r in c.fetchall())
        c.execute('''SELECT FolderId, PrincipalType, PrincipalId, PermissionMode, ApplyToChildren,
            CanViewFolder, CanViewDocuments, CanOpenFiles, CanAddDocuments, CanEditDocuments,
            CanDeleteDocuments, CanPrintDocuments, CanGrantPermission, CanCreateSubFolders
            FROM dbo.ArchiveFolderPermissionsAdvanced WITH (HOLDLOCK);''')
        for r in c.fetchall():
            bits = _bits(ACTIONS, r[5:14])
            mode = str(r[3]).upper()
            self.rules[int(r[0])].append(((str(r[1]).upper(), int(r[2])), bool(r[4]),
                                          bits if mode == 'ALLOW' else set(), bits if mode == 'DENY' else set()))
        c.execute('SELECT FolderId, UserId, CanView, CanAdd, CanEdit, CanDelete, CanGrant FROM dbo.ArchiveFolderPermissions WITH (HOLDLOCK);')
        for r in c.fetchall():
            allow = (READ if r[2] else set()) | ({'add','subfolder'} if r[3] else set()) | ({'edit'} if r[4] else set()) | ({'delete'} if r[5] else set()) | ({'grant'} if r[6] else set())
            self.rules[int(r[0])].append((('USER',int(r[1])), False, allow, set(ACTIONS)-allow))
        if not folders_only:
            c.execute('SELECT DocumentId, UserId, CanView, CanEdit, CanDelete FROM dbo.ArchiveDocumentPermissions WITH (HOLDLOCK);')
            for r in c.fetchall():
                self.doc_rules[int(r[0])].append((int(r[1]),_bits(('view','edit','delete'),r[2:5])))
        c.close()

    def _chain(self, folder_id):
        chain = []
        while folder_id is not None:
            if folder_id in chain or folder_id not in self.folders:
                return None
            chain.append(folder_id)
            folder_id = self.folders[folder_id][0]
        return chain

    def _rule_allows(self, chain, action):
        rules = [r for depth, f in enumerate(chain) for r in self.rules.get(f, ()) if depth == 0 or r[1]]
        if not rules:
            return True
        matched = [r for r in rules if r[0] in self.principals]
        return not any(action in r[3] for r in matched) and any(action in r[2] for r in matched)

    def folder(self, folder_id, action='folder'):
        if folder_id is None or action not in ACTIONS:
            return False
        chain = self._chain(folder_id)
        if not chain:
            return False
        if any(self.folders[f][1] >= 2 for f in chain) and not has_permission(self.permissions,'ArchiveSecret','view'):
            return False
        return all(self._rule_allows(chain[i:], 'folder') for i in range(len(chain))) and self._rule_allows(chain, action)

    def document(self, document_id, action='view'):
        row = self.documents.get(document_id)
        if row is None:
            return False
        folder, owner, secrecy = row
        secret_action = 'delete' if action == 'delete' else 'edit' if action == 'edit' else 'view'
        if secrecy >= 2 and not has_permission(self.permissions,'ArchiveSecret',secret_action):
            return False
        if folder is not None and not self.folder(folder, action):
            return False
        if folder is None and self.rules:
            return False
        # Opening/printing requires metadata visibility as well.
        required = 'view' if action in ('open','print') else action
        if action in ('open','print') and folder is not None and not self.folder(folder,'view'):
            return False
        rows = self.doc_rules.get(document_id, ())
        if rows:
            own = [bits for user,bits in rows if user == self.actor]
            if own:
                return all(required in bits and 'view' in bits for bits in own)
            return owner == self.actor
        return True

    def require_folder(self, folder_id, action):
        if not self.folder(folder_id, action):
            raise PermissionError('لا توجد صلاحية للمجلد المطلوب.')

    def require_document(self, document_id, action):
        if not self.document(document_id, action):
            raise PermissionError('لا توجد صلاحية للوثيقة المطلوبة.')

    def require_file(self, file_id):
        self.require_document(self.files.get(file_id), 'open')
