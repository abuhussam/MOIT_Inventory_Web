IF OBJECT_ID(N'dbo.PostingRequests',N'U') IS NULL
    CREATE TABLE dbo.PostingRequests (
        Operation nvarchar(64) NOT NULL, ActorId int NOT NULL, RequestId uniqueidentifier NOT NULL,
        PayloadHash char(64) NOT NULL, ResponseJson nvarchar(max) NOT NULL,
        CONSTRAINT PK_PostingRequests PRIMARY KEY(Operation,ActorId,RequestId)
    );
GO
IF EXISTS (SELECT 1 FROM dbo.JournalHeaders WHERE Status <> N'DRAFT' AND TotalDebitBase <> TotalCreditBase)
    THROW 51017,N'توجد قيود سابقة غير متوازنة. راجع كشف الفروق قبل تفعيل الترحيل.',1;
IF OBJECT_ID(N'dbo.CK_JournalHeaders_ExactBalance',N'C') IS NULL
    ALTER TABLE dbo.JournalHeaders WITH CHECK ADD CONSTRAINT CK_JournalHeaders_ExactBalance
    CHECK (Status=N'DRAFT' OR TotalDebitBase=TotalCreditBase);
GO
IF COL_LENGTH(N'dbo.ItemCosts',N'CarryingValueBase') IS NULL
    ALTER TABLE dbo.ItemCosts ADD CarryingValueBase decimal(18,4) NULL;
GO
