/* ============================================================================
   ERP Phase 3 — Treasury, Cash Boxes, Bank Accounts, Vouchers & Cheques (v13.2)
   100% Idempotent Incremental Script — ZERO modifications to 001..007 tables.
   ============================================================================ */
SET NOCOUNT ON;
GO

/* 1. Ensure Default Posting Leaf Accounts under 1101 (Cash) and 1102 (Banks) */
DECLARE @CashParentId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1101');
IF @CashParentId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'110101')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'110101', N'الصندوق الرئيسي', @CashParentId, N'ASSET', N'DEBIT', 1, 0, 1, 1);
END
GO

DECLARE @BankParentId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'1102');
IF @BankParentId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.ChartOfAccounts WHERE AccountCode = N'110201')
BEGIN
    INSERT INTO dbo.ChartOfAccounts
        (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive)
    VALUES
        (N'110201', N'الحساب البنكي الرئيسي', @BankParentId, N'ASSET', N'DEBIT', 1, 0, 1, 1);
END
GO

/* 2. Seed PDC_PAYABLE control account (2102) in dbo.AccountingSettings */
DECLARE @PdcPayId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'2102');
IF @PdcPayId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.AccountingSettings WHERE SettingKey = N'PDC_PAYABLE')
BEGIN
    INSERT INTO dbo.AccountingSettings (SettingKey, AccountId) VALUES (N'PDC_PAYABLE', @PdcPayId);
END
GO

/* 3. dbo.CashBoxes */
IF OBJECT_ID(N'dbo.CashBoxes', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.CashBoxes (
        CashBoxId   INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        BoxCode     NVARCHAR(30)      NOT NULL UNIQUE,
        BoxName     NVARCHAR(150)     NOT NULL,
        BranchId    INT               NOT NULL CONSTRAINT FK_CashBoxes_Branch REFERENCES dbo.Branches(BranchId),
        AccountId   INT               NOT NULL CONSTRAINT FK_CashBoxes_Account REFERENCES dbo.ChartOfAccounts(AccountId),
        CurrencyId  INT               NOT NULL CONSTRAINT FK_CashBoxes_Currency REFERENCES dbo.Currencies(CurrencyId),
        IsActive    BIT               NOT NULL CONSTRAINT DF_CashBoxes_Active DEFAULT (1),
        CreatedAt   DATETIME2(0)      NOT NULL CONSTRAINT DF_CashBoxes_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 4. dbo.BankAccounts */
IF OBJECT_ID(N'dbo.BankAccounts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.BankAccounts (
        BankAccountId INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        BankCode      NVARCHAR(30)      NOT NULL UNIQUE,
        BankName      NVARCHAR(150)     NOT NULL,
        AccountNumber NVARCHAR(80)      NOT NULL DEFAULT (N''),
        IBAN          NVARCHAR(80)      NOT NULL DEFAULT (N''),
        BranchId      INT               NOT NULL CONSTRAINT FK_BankAccounts_Branch REFERENCES dbo.Branches(BranchId),
        AccountId     INT               NOT NULL CONSTRAINT FK_BankAccounts_Account REFERENCES dbo.ChartOfAccounts(AccountId),
        CurrencyId    INT               NOT NULL CONSTRAINT FK_BankAccounts_Currency REFERENCES dbo.Currencies(CurrencyId),
        IsActive      BIT               NOT NULL CONSTRAINT DF_BankAccounts_Active DEFAULT (1),
        CreatedAt     DATETIME2(0)      NOT NULL CONSTRAINT DF_BankAccounts_CreatedAt DEFAULT (SYSDATETIME())
    );
END
GO

/* 5. dbo.TreasuryVouchers (Receipt & Payment Vouchers) */
IF OBJECT_ID(N'dbo.TreasuryVouchers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TreasuryVouchers (
        VoucherId         INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        VoucherNo         NVARCHAR(40)      NOT NULL UNIQUE,
        VoucherType       NVARCHAR(20)      NOT NULL CONSTRAINT CK_TV_Type CHECK (VoucherType IN (N'RECEIPT', N'PAYMENT')),
        PaymentMethod     NVARCHAR(20)      NOT NULL CONSTRAINT CK_TV_Method CHECK (PaymentMethod IN (N'CASH', N'BANK', N'CHEQUE')),
        VoucherDate       DATE              NOT NULL,
        BranchId          INT               NOT NULL CONSTRAINT FK_TV_Branch REFERENCES dbo.Branches(BranchId),
        CashBoxId         INT               NULL     CONSTRAINT FK_TV_CashBox REFERENCES dbo.CashBoxes(CashBoxId),
        BankAccountId     INT               NULL     CONSTRAINT FK_TV_BankAccount REFERENCES dbo.BankAccounts(BankAccountId),
        CounterAccountId  INT               NOT NULL CONSTRAINT FK_TV_CounterAcc REFERENCES dbo.ChartOfAccounts(AccountId),
        CostCenterId      INT               NULL     CONSTRAINT FK_TV_CostCenter REFERENCES dbo.CostCenters(CostCenterId),
        CurrencyId        INT               NOT NULL CONSTRAINT FK_TV_Currency REFERENCES dbo.Currencies(CurrencyId),
        ExchangeRate      DECIMAL(18,6)     NOT NULL CONSTRAINT DF_TV_Rate DEFAULT (1.0),
        AmountForeign     DECIMAL(18,4)     NOT NULL CONSTRAINT CK_TV_AmtF CHECK (AmountForeign > 0),
        AmountBase        DECIMAL(18,4)     NOT NULL CONSTRAINT CK_TV_AmtB CHECK (AmountBase > 0),
        PartyName         NVARCHAR(200)     NOT NULL DEFAULT (N''),
        Description       NVARCHAR(400)     NOT NULL,
        Status            NVARCHAR(20)      NOT NULL CONSTRAINT DF_TV_Status DEFAULT (N'POSTED')
                                            CONSTRAINT CK_TV_Status CHECK (Status IN (N'POSTED', N'CANCELLED')),
        JournalId         INT               NOT NULL CONSTRAINT FK_TV_Journal REFERENCES dbo.JournalHeaders(JournalId),
        ReversalJournalId INT               NULL     CONSTRAINT FK_TV_RevJournal REFERENCES dbo.JournalHeaders(JournalId),
        CreatedBy         INT               NOT NULL,
        CreatedAt         DATETIME2(0)      NOT NULL CONSTRAINT DF_TV_CreatedAt DEFAULT (SYSDATETIME())
    );
    CREATE INDEX IX_TreasuryVouchers_DateType ON dbo.TreasuryVouchers (VoucherDate DESC, VoucherType, Status);
END
GO

/* 6. dbo.Cheques (Post-Dated & Bank Cheques Lifecycle) */
IF OBJECT_ID(N'dbo.Cheques', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Cheques (
        ChequeId          INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        ChequeNo          NVARCHAR(60)      NOT NULL,
        ChequeType        NVARCHAR(20)      NOT NULL CONSTRAINT CK_CHQ_Type CHECK (ChequeType IN (N'INCOMING', N'OUTGOING')),
        VoucherId         INT               NULL     CONSTRAINT FK_CHQ_Voucher REFERENCES dbo.TreasuryVouchers(VoucherId),
        BankName          NVARCHAR(150)     NOT NULL DEFAULT (N''),
        BankAccountId     INT               NULL     CONSTRAINT FK_CHQ_BankAcc REFERENCES dbo.BankAccounts(BankAccountId),
        IssueDate         DATE              NOT NULL,
        DueDate           DATE              NOT NULL,
        PartyName         NVARCHAR(200)     NOT NULL DEFAULT (N''),
        CounterAccountId  INT               NOT NULL CONSTRAINT FK_CHQ_CounterAcc REFERENCES dbo.ChartOfAccounts(AccountId),
        BranchId          INT               NOT NULL CONSTRAINT FK_CHQ_Branch REFERENCES dbo.Branches(BranchId),
        CurrencyId        INT               NOT NULL CONSTRAINT FK_CHQ_Currency REFERENCES dbo.Currencies(CurrencyId),
        ExchangeRate      DECIMAL(18,6)     NOT NULL CONSTRAINT DF_CHQ_Rate DEFAULT (1.0),
        AmountForeign     DECIMAL(18,4)     NOT NULL CONSTRAINT CK_CHQ_AmtF CHECK (AmountForeign > 0),
        AmountBase        DECIMAL(18,4)     NOT NULL CONSTRAINT CK_CHQ_AmtB CHECK (AmountBase > 0),
        Status            NVARCHAR(20)      NOT NULL CONSTRAINT DF_CHQ_Status DEFAULT (N'PENDING')
                                            CONSTRAINT CK_CHQ_Status CHECK (Status IN (N'PENDING', N'CLEARED', N'BOUNCED', N'CANCELLED')),
        ClearingJournalId INT               NULL     CONSTRAINT FK_CHQ_ClearJv REFERENCES dbo.JournalHeaders(JournalId),
        StatusNotes       NVARCHAR(300)     NOT NULL DEFAULT (N''),
        CreatedBy         INT               NOT NULL,
        CreatedAt         DATETIME2(0)      NOT NULL CONSTRAINT DF_CHQ_CreatedAt DEFAULT (SYSDATETIME())
    );
    CREATE INDEX IX_Cheques_DueStatus ON dbo.Cheques (Status, DueDate ASC);
END
GO

/* 7. Seed Default Main Cash Box & Main Bank Account */
DECLARE @MainBrId INT = (SELECT TOP 1 BranchId FROM dbo.Branches ORDER BY IsMain DESC, BranchId ASC);
DECLARE @BaseCurId INT = (SELECT TOP 1 CurrencyId FROM dbo.Currencies ORDER BY IsBase DESC, CurrencyId ASC);
DECLARE @CashAccId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'110101');
DECLARE @BankAccId INT = (SELECT TOP 1 AccountId FROM dbo.ChartOfAccounts WHERE AccountCode = N'110201');

IF @MainBrId IS NOT NULL AND @BaseCurId IS NOT NULL AND @CashAccId IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM dbo.CashBoxes WHERE BoxCode = N'BOX-01')
BEGIN
    INSERT INTO dbo.CashBoxes (BoxCode, BoxName, BranchId, AccountId, CurrencyId, IsActive)
    VALUES (N'BOX-01', N'الصندوق الرئيسي', @MainBrId, @CashAccId, @BaseCurId, 1);
END

IF @MainBrId IS NOT NULL AND @BaseCurId IS NOT NULL AND @BankAccId IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM dbo.BankAccounts WHERE BankCode = N'BNK-01')
BEGIN
    INSERT INTO dbo.BankAccounts (BankCode, BankName, AccountNumber, IBAN, BranchId, AccountId, CurrencyId, IsActive)
    VALUES (N'BNK-01', N'الحساب البنكي الرئيسي', N'0001-000001', N'', @MainBrId, @BankAccId, @BaseCurId, 1);
END
GO

/* 8. Grant Admin RBAC Permissions for Phase 3 Screens */
DECLARE @AdminId INT = (SELECT TOP 1 UserId FROM dbo.Users WHERE Username = N'admin');
IF @AdminId IS NOT NULL
BEGIN
    DECLARE @Screens TABLE (ScreenName NVARCHAR(100));
    INSERT INTO @Screens VALUES (N'TreasurySetup'), (N'TreasuryVouchers'), (N'ChequesRegister');
    INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminId, S.ScreenName, 1, 1, 1, 1, 1
    FROM @Screens S
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.UserPermissions UP WHERE UP.UserId = @AdminId AND UP.ScreenName = S.ScreenName
    );
END
GO
