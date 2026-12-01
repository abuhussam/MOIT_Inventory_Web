/* ============================================================================
   023_MakerChecker.sql
   v19.0 Phase 5 — Optional Dual Approval (Maker-Checker) Queue & Audit
   Target: Microsoft SQL Server 2014 (Compatibility Level 120), 100% Idempotent
   ============================================================================ */
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF OBJECT_ID(N'dbo.ApprovalRequests', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ApprovalRequests (
        RequestId          INT            IDENTITY(1,1) NOT NULL CONSTRAINT PK_ApprovalRequests PRIMARY KEY,
        RequestNo          NVARCHAR(40)   NOT NULL CONSTRAINT UQ_ApprovalRequests_No UNIQUE,
        ModuleCode         NVARCHAR(40)   NOT NULL,
        EntityType         NVARCHAR(40)   NOT NULL,
        EntityId           INT            NULL,
        DocumentNo         NVARCHAR(60)   NOT NULL CONSTRAINT DF_ApprovalRequests_DocNo DEFAULT (N''),
        AmountBase         DECIMAL(18,4)  NOT NULL CONSTRAINT DF_ApprovalRequests_Amt DEFAULT (0),
        SummaryAr          NVARCHAR(400)  NOT NULL,
        PayloadJson        NVARCHAR(MAX)  NOT NULL CONSTRAINT DF_ApprovalRequests_Payload DEFAULT (N'{}'),
        Status             NVARCHAR(20)   NOT NULL CONSTRAINT DF_ApprovalRequests_Status DEFAULT (N'PENDING'),
        MakerUserId        INT            NOT NULL,
        MakerAt            DATETIME2(0)   NOT NULL CONSTRAINT DF_ApprovalRequests_MakerAt DEFAULT (SYSDATETIME()),
        CheckerUserId      INT            NULL,
        CheckerAt          DATETIME2(0)   NULL,
        DecisionNote       NVARCHAR(400)  NOT NULL CONSTRAINT DF_ApprovalRequests_Note DEFAULT (N''),
        ExecutedResultJson NVARCHAR(MAX)  NOT NULL CONSTRAINT DF_ApprovalRequests_Res DEFAULT (N'{}')
    );
END

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_ApprovalRequests_Status' AND object_id = OBJECT_ID(N'dbo.ApprovalRequests'))
    CREATE INDEX IX_ApprovalRequests_Status ON dbo.ApprovalRequests (Status, MakerAt DESC);

IF OBJECT_ID(N'dbo.ApprovalRequests', N'U') IS NULL
BEGIN
    THROW 51023, N'فشل التحقق من مخطط الاعتماد المزدوج (023_MakerChecker.sql).', 1;
END
GO
