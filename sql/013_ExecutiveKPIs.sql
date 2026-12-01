/* ============================================================================
   ERP Phase 8 — Executive KPIs Command Center RBAC & Views (v14.0 Gold Master)
   100% Idempotent Incremental Script — ZERO modifications to 001..012 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* Grant Admin RBAC Permission for ExecutiveKPIs (Screen #40) */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.UserPermissions WHERE UserId = @AdminId AND ScreenName = N'ExecutiveKPIs')
BEGIN
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    VALUES (@AdminId, N'ExecutiveKPIs', 1, 1, 1, 1, 1);
END
GO
