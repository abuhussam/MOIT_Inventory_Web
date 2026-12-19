-- Run through db_bootstrap under the existing migration transaction.
-- No voucher is rewritten. Before first use, restore the verified pre-upgrade
-- backup to roll back. Never downgrade over pending or rejected documents.
DECLARE @tv int=OBJECT_ID(N'dbo.TreasuryVouchers',N'U');
IF @tv IS NULL OR OBJECT_ID(N'dbo.ApprovalRequests',N'U') IS NULL
 OR NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=@tv AND name=N'JournalId'
    AND system_type_id=56 AND is_computed=0)
 OR NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id=@tv AND name=N'FK_TV_Journal'
    AND referenced_object_id=OBJECT_ID(N'dbo.JournalHeaders') AND is_disabled=0 AND is_not_trusted=0)
 THROW 51041,N'مخطط سندات الخزينة أو مرجع قيدها غير مطابق.',1;

IF OBJECT_ID(N'dbo.CK_TV_ApprovalState',N'C') IS NULL
BEGIN
 IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=@tv AND name=N'CK_TV_Status'
    AND is_disabled=0 AND is_not_trusted=0
    AND REPLACE(definition,N' ',N'') IN
     (N'([Status]=N''CANCELLED''OR[Status]=N''POSTED'')',N'([Status]=N''POSTED''OR[Status]=N''CANCELLED'')'))
  THROW 51041,N'قيد حالة سند الخزينة غير مطابق للإصدار السابق.',1;
 IF EXISTS (SELECT 1 FROM dbo.TreasuryVouchers WITH (TABLOCKX,HOLDLOCK)
    WHERE Status NOT IN (N'POSTED',N'CANCELLED') OR JournalId IS NULL)
  THROW 51041,N'توجد سندات تحتاج مراجعة قبل الترقية.',1;
 ALTER TABLE dbo.TreasuryVouchers DROP CONSTRAINT CK_TV_Status;
 ALTER TABLE dbo.TreasuryVouchers ALTER COLUMN JournalId INT NULL;
 ALTER TABLE dbo.TreasuryVouchers WITH CHECK ADD CONSTRAINT CK_TV_ApprovalState CHECK (
   (Status IN (N'POSTED',N'CANCELLED') AND JournalId IS NOT NULL)
   OR (Status IN (N'PENDING_APPROVAL',N'REJECTED') AND JournalId IS NULL AND ReversalJournalId IS NULL));
END;
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=@tv AND name=N'CK_TV_ApprovalState'
               AND is_disabled=0 AND is_not_trusted=0)
 OR NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=@tv AND name=N'JournalId' AND is_nullable=1)
 THROW 51041,N'لم يكتمل التحقق من قيد حالات الاعتماد.',1;
GO
