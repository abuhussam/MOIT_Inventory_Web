-- SQL Server 2014: preserve legacy invoice types and add explicit MIXED evidence.
IF COL_LENGTH(N'dbo.SalesInvoices',N'InitialPaidBase') IS NULL
    ALTER TABLE dbo.SalesInvoices ADD InitialPaidBase DECIMAL(18,4) NULL;
GO
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.SalesInvoices') AND name=N'CK_SI_PayType')
    ALTER TABLE dbo.SalesInvoices DROP CONSTRAINT CK_SI_PayType;
ALTER TABLE dbo.SalesInvoices WITH CHECK ADD CONSTRAINT CK_SI_PayType
    CHECK(PaymentType IN(N'CASH',N'BANK',N'CREDIT',N'MIXED'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.SalesInvoices') AND name=N'CK_SI_InitialMixedPaid')
    ALTER TABLE dbo.SalesInvoices WITH CHECK ADD CONSTRAINT CK_SI_InitialMixedPaid
    CHECK((PaymentType<>N'MIXED' AND InitialPaidBase IS NULL)
       OR (PaymentType=N'MIXED' AND InitialPaidBase IS NOT NULL AND InitialPaidBase>=0
           AND InitialPaidBase<=NetTotalBase AND PaidAmountBase>=InitialPaidBase
           AND CashBoxId IS NULL AND BankAccountId IS NULL AND ExchangeRate=1));
GO
IF OBJECT_ID(N'dbo.PosInvoicePayments',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PosInvoicePayments(
        InvoiceId INT NOT NULL REFERENCES dbo.SalesInvoices(InvoiceId),
        Method NVARCHAR(8) NOT NULL CHECK(Method IN(N'CASH',N'BANK',N'CREDIT')),
        TargetId INT NOT NULL CHECK(TargetId>0),
        AccountId INT NOT NULL REFERENCES dbo.ChartOfAccounts(AccountId),
        AmountBase DECIMAL(18,4) NOT NULL CHECK(AmountBase>0),
        CONSTRAINT PK_PosInvoicePayments PRIMARY KEY(InvoiceId,Method,TargetId),
        CONSTRAINT UQ_PosInvoicePayments_Account UNIQUE(InvoiceId,AccountId)
    );
END;
GO
IF OBJECT_ID(N'dbo.PosShiftInvoices',N'U') IS NULL
BEGIN
    CREATE TABLE dbo.PosShiftInvoices(
        InvoiceId INT NOT NULL PRIMARY KEY REFERENCES dbo.SalesInvoices(InvoiceId),
        ShiftId UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.PosShifts(ShiftId),
        CashReceived DECIMAL(18,4) NULL CHECK(CashReceived>=0),
        CashChange DECIMAL(18,4) NULL CHECK(CashChange>=0),
        CONSTRAINT CK_PosShiftInvoices_Tender CHECK(
          (CashReceived IS NULL AND CashChange IS NULL)
          OR (CashReceived IS NOT NULL AND CashChange IS NOT NULL AND CashReceived>=CashChange))
    );
    CREATE INDEX IX_PosShiftInvoices_Shift ON dbo.PosShiftInvoices(ShiftId,InvoiceId);
END;
GO
