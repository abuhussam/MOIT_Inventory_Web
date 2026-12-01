-- Read-only gate for financial posting.
IF OBJECT_ID(N'dbo.PostingRequests',N'U') IS NULL OR COL_LENGTH(N'dbo.ItemCosts',N'CarryingValueBase') IS NULL
    OR NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.JournalHeaders')
      AND name=N'CK_JournalHeaders_ExactBalance' AND is_disabled=0 AND is_not_trusted=0)
    THROW 51018,N'مخطط الترحيل المالي غير مكتمل أو قيد التوازن غير مفعل.',1;
