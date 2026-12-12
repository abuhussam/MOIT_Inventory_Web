-- SQL2014, additive state extension. Retain abandoned drafts for audit.
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.PosDrafts') AND name=N'CK_PosDrafts_Status')
    ALTER TABLE dbo.PosDrafts DROP CONSTRAINT CK_PosDrafts_Status;
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.PosDrafts') AND name=N'CK_PosDrafts_State')
    ALTER TABLE dbo.PosDrafts DROP CONSTRAINT CK_PosDrafts_State;
ALTER TABLE dbo.PosDrafts WITH CHECK ADD CONSTRAINT CK_PosDrafts_Status
    CHECK(Status IN(N'SUSPENDED',N'CLAIMED',N'POSTED',N'DISCARDED'));
ALTER TABLE dbo.PosDrafts WITH CHECK ADD CONSTRAINT CK_PosDrafts_State CHECK(
    (Status IN(N'SUSPENDED',N'DISCARDED') AND ClaimId IS NULL AND InvoiceId IS NULL)
    OR (Status=N'CLAIMED' AND ClaimId IS NOT NULL AND InvoiceId IS NULL)
    OR (Status=N'POSTED' AND ClaimId IS NOT NULL AND InvoiceId IS NOT NULL));
GO
