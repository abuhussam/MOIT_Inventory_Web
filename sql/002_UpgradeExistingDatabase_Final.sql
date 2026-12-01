/* ============================================================
   002_UpgradeExistingDatabase_Final.sql
   Purpose: Safe upgrade for an existing LocalInventoryDB.
   Notes: All included scripts are idempotent where possible.
   ============================================================ */

USE [LocalInventoryDB]
GO



/* ===== BEGIN 008_UpgradeScripts.sql ===== */

/* ============================================================
   008_UpgradeScripts.sql
   Project : LocalInventorySystem
   Purpose : Upgrade existing old database safely
   Notes   :
   - Do NOT use this as first-install script.
   - For fresh database installation, run:
       001_CreateDatabaseAndTables.sql
       002_CreateTypes.sql
       003_CreateViews.sql
       004_MainProcedures.sql
       005_ReportProcedures.sql
       006_IndexesAndConstraints.sql
       007_SeedData.sql
   - This script is only for existing older databases.
   ============================================================ */

USE [LocalInventoryDB]
GO

/* ============================================================
   Upgrade 01: Ensure DatabaseVersion Table Exists
   ============================================================ */

IF OBJECT_ID(N'dbo.DatabaseVersion', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.DatabaseVersion
    (
        VersionId INT IDENTITY(1,1) NOT NULL,
        VersionNo INT NOT NULL,
        VersionName NVARCHAR(150) NOT NULL,
        AppliedAt DATETIME NOT NULL CONSTRAINT DF_DatabaseVersion_AppliedAt DEFAULT(GETDATE()),

        CONSTRAINT PK_DatabaseVersion PRIMARY KEY CLUSTERED (VersionId)
    );
END
GO

/* ============================================================
   Upgrade 02: Ensure Users PasswordSalt Column Exists
   ============================================================ */

IF COL_LENGTH(N'dbo.Users', N'PasswordSalt') IS NULL
BEGIN
    ALTER TABLE dbo.Users
    ADD PasswordSalt NVARCHAR(100) NULL;
END
GO

/* ============================================================
   Upgrade 03: Secure Users Password Saving
   Purpose:
   - Replace old usp_SaveUser that accepted @Password
   - New version accepts @PasswordHash and @PasswordSalt
   - Existing users are preserved
   ============================================================ */

IF OBJECT_ID(N'dbo.usp_SaveUser', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_SaveUser;
GO

CREATE PROCEDURE dbo.usp_SaveUser
(
    @UserId INT OUTPUT,
    @Username NVARCHAR(100),
    @PasswordHash NVARCHAR(256) = NULL,
    @PasswordSalt NVARCHAR(100) = NULL,
    @FullName NVARCHAR(200),
    @IsActive BIT
)
AS
BEGIN
    SET NOCOUNT ON;

    SET @Username = LTRIM(RTRIM(ISNULL(@Username, N'')));
    SET @FullName = LTRIM(RTRIM(ISNULL(@FullName, N'')));

    IF @Username = N''
    BEGIN
        RAISERROR(N'اسم المستخدم مطلوب.', 16, 1);
        RETURN;
    END;

    IF @FullName = N''
    BEGIN
        RAISERROR(N'الاسم الكامل مطلوب.', 16, 1);
        RETURN;
    END;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.Users
        WHERE Username = @Username
          AND UserId <> ISNULL(@UserId, 0)
    )
    BEGIN
        RAISERROR(N'اسم المستخدم موجود مسبقاً.', 16, 1);
        RETURN;
    END;

    IF ISNULL(@UserId, 0) = 0
    BEGIN
        IF @PasswordHash IS NULL OR LTRIM(RTRIM(@PasswordHash)) = N''
           OR @PasswordSalt IS NULL OR LTRIM(RTRIM(@PasswordSalt)) = N''
        BEGIN
            RAISERROR(N'كلمة المرور مطلوبة عند إضافة مستخدم جديد.', 16, 1);
            RETURN;
        END;

        INSERT INTO dbo.Users
        (
            Username,
            PasswordHash,
            PasswordSalt,
            FullName,
            IsActive,
            CreatedAt
        )
        VALUES
        (
            @Username,
            @PasswordHash,
            @PasswordSalt,
            @FullName,
            @IsActive,
            GETDATE()
        );

        SET @UserId = SCOPE_IDENTITY();
    END
    ELSE
    BEGIN
        IF NOT EXISTS
        (
            SELECT 1
            FROM dbo.Users
            WHERE UserId = @UserId
        )
        BEGIN
            RAISERROR(N'المستخدم غير موجود.', 16, 1);
            RETURN;
        END;

        UPDATE dbo.Users
        SET
            Username = @Username,
            FullName = @FullName,
            IsActive = @IsActive
        WHERE UserId = @UserId;

        IF @PasswordHash IS NOT NULL AND LTRIM(RTRIM(@PasswordHash)) <> N''
           AND @PasswordSalt IS NOT NULL AND LTRIM(RTRIM(@PasswordSalt)) <> N''
        BEGIN
            UPDATE dbo.Users
            SET
                PasswordHash = @PasswordHash,
                PasswordSalt = @PasswordSalt
            WHERE UserId = @UserId;
        END;
    END;
END;
GO

/* ============================================================
   Upgrade 04: Ensure ReportHeaderSettings Table Exists
   ============================================================ */

IF OBJECT_ID(N'dbo.ReportHeaderSettings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ReportHeaderSettings
    (
        SettingId INT IDENTITY(1,1) NOT NULL,
        CompanyName NVARCHAR(200) NOT NULL,
        SystemName NVARCHAR(200) NULL,
        ReportHeaderTitle NVARCHAR(200) NULL,
        AddressLine NVARCHAR(300) NULL,
        PhoneNumber NVARCHAR(100) NULL,
        EmailAddress NVARCHAR(150) NULL,
        FooterText NVARCHAR(500) NULL,
        LogoImage VARBINARY(MAX) NULL,
        HeaderImage VARBINARY(MAX) NULL,
        LogoFileName NVARCHAR(250) NULL,
        HeaderFileName NVARCHAR(250) NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_ReportHeaderSettings_IsActive DEFAULT(1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_ReportHeaderSettings_CreatedAt DEFAULT(GETDATE()),
        UpdatedAt DATETIME NULL,

        CONSTRAINT PK_ReportHeaderSettings PRIMARY KEY CLUSTERED (SettingId)
    );
END
GO

/* ============================================================
   Upgrade 05: Ensure New ReportHeaderSettings Columns Exist
   ============================================================ */

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'SystemName') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD SystemName NVARCHAR(200) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'ReportHeaderTitle') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD ReportHeaderTitle NVARCHAR(200) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'AddressLine') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD AddressLine NVARCHAR(300) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'PhoneNumber') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD PhoneNumber NVARCHAR(100) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'EmailAddress') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD EmailAddress NVARCHAR(150) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'FooterText') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD FooterText NVARCHAR(500) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'LogoImage') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD LogoImage VARBINARY(MAX) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'HeaderImage') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD HeaderImage VARBINARY(MAX) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'LogoFileName') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD LogoFileName NVARCHAR(250) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'HeaderFileName') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD HeaderFileName NVARCHAR(250) NULL;
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'IsActive') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD IsActive BIT NOT NULL CONSTRAINT DF_ReportHeaderSettings_IsActive_Upgrade DEFAULT(1);
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'CreatedAt') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD CreatedAt DATETIME NOT NULL CONSTRAINT DF_ReportHeaderSettings_CreatedAt_Upgrade DEFAULT(GETDATE());
END
GO

IF COL_LENGTH(N'dbo.ReportHeaderSettings', N'UpdatedAt') IS NULL
BEGIN
    ALTER TABLE dbo.ReportHeaderSettings
    ADD UpdatedAt DATETIME NULL;
END
GO

/* ============================================================
   Upgrade 06: Insert Default Report Header Settings
   ============================================================ */

IF NOT EXISTS
(
    SELECT 1
    FROM dbo.ReportHeaderSettings
    WHERE IsActive = 1
)
BEGIN
    INSERT INTO dbo.ReportHeaderSettings
    (
        CompanyName,
        SystemName,
        ReportHeaderTitle,
        AddressLine,
        PhoneNumber,
        EmailAddress,
        FooterText,
        IsActive,
        CreatedAt
    )
    VALUES
    (
        N'اسم الجهة',
        N'نظام إدارة المخازن',
        N'تقارير المخزون',
        N'العنوان',
        N'الهاتف',
        N'البريد الإلكتروني',
        N'تم إنشاء هذا التقرير بواسطة نظام إدارة المخازن',
        1,
        GETDATE()
    );
END
GO

/* ============================================================
   Upgrade 07: Get Active Report Header Settings Procedure
   ============================================================ */

IF OBJECT_ID(N'dbo.usp_GetActiveReportHeaderSettings', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_GetActiveReportHeaderSettings;
GO

CREATE PROCEDURE dbo.usp_GetActiveReportHeaderSettings
AS
BEGIN
    SET NOCOUNT ON;

    SELECT TOP 1
        SettingId,
        CompanyName,
        SystemName,
        ReportHeaderTitle,
        AddressLine,
        PhoneNumber,
        EmailAddress,
        FooterText,
        LogoImage,
        HeaderImage,
        LogoFileName,
        HeaderFileName,
        IsActive,
        CreatedAt,
        UpdatedAt
    FROM dbo.ReportHeaderSettings
    WHERE IsActive = 1
    ORDER BY SettingId DESC;
END
GO

/* ============================================================
   Upgrade 08: Save Report Header Settings Procedure
   ============================================================ */

IF OBJECT_ID(N'dbo.usp_SaveReportHeaderSettings', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_SaveReportHeaderSettings;
GO

CREATE PROCEDURE dbo.usp_SaveReportHeaderSettings
(
    @SettingId INT OUTPUT,

    @CompanyName NVARCHAR(200),
    @SystemName NVARCHAR(200) = NULL,
    @ReportHeaderTitle NVARCHAR(200) = NULL,

    @AddressLine NVARCHAR(300) = NULL,
    @PhoneNumber NVARCHAR(100) = NULL,
    @EmailAddress NVARCHAR(150) = NULL,
    @FooterText NVARCHAR(500) = NULL,

    @LogoImage VARBINARY(MAX) = NULL,
    @HeaderImage VARBINARY(MAX) = NULL,

    @LogoFileName NVARCHAR(250) = NULL,
    @HeaderFileName NVARCHAR(250) = NULL,

    @ClearLogo BIT = 0,
    @ClearHeaderImage BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SET @CompanyName = LTRIM(RTRIM(ISNULL(@CompanyName, N'')));

    SET @SystemName = NULLIF(LTRIM(RTRIM(ISNULL(@SystemName, N''))), N'');
    SET @ReportHeaderTitle = NULLIF(LTRIM(RTRIM(ISNULL(@ReportHeaderTitle, N''))), N'');
    SET @AddressLine = NULLIF(LTRIM(RTRIM(ISNULL(@AddressLine, N''))), N'');
    SET @PhoneNumber = NULLIF(LTRIM(RTRIM(ISNULL(@PhoneNumber, N''))), N'');
    SET @EmailAddress = NULLIF(LTRIM(RTRIM(ISNULL(@EmailAddress, N''))), N'');
    SET @FooterText = NULLIF(LTRIM(RTRIM(ISNULL(@FooterText, N''))), N'');

    SET @LogoFileName = NULLIF(LTRIM(RTRIM(ISNULL(@LogoFileName, N''))), N'');
    SET @HeaderFileName = NULLIF(LTRIM(RTRIM(ISNULL(@HeaderFileName, N''))), N'');

    IF @CompanyName = N''
    BEGIN
        RAISERROR(N'اسم الجهة مطلوب.', 16, 1);
        RETURN;
    END;

    IF ISNULL(@SettingId, 0) = 0
    BEGIN
        UPDATE dbo.ReportHeaderSettings
        SET
            IsActive = 0,
            UpdatedAt = GETDATE()
        WHERE IsActive = 1;

        INSERT INTO dbo.ReportHeaderSettings
        (
            CompanyName,
            SystemName,
            ReportHeaderTitle,
            AddressLine,
            PhoneNumber,
            EmailAddress,
            FooterText,
            LogoImage,
            HeaderImage,
            LogoFileName,
            HeaderFileName,
            IsActive,
            CreatedAt
        )
        VALUES
        (
            @CompanyName,
            @SystemName,
            @ReportHeaderTitle,
            @AddressLine,
            @PhoneNumber,
            @EmailAddress,
            @FooterText,
            @LogoImage,
            @HeaderImage,
            @LogoFileName,
            @HeaderFileName,
            1,
            GETDATE()
        );

        SET @SettingId = SCOPE_IDENTITY();
    END
    ELSE
    BEGIN
        IF NOT EXISTS
        (
            SELECT 1
            FROM dbo.ReportHeaderSettings
            WHERE SettingId = @SettingId
        )
        BEGIN
            RAISERROR(N'إعدادات رأس التقرير غير موجودة.', 16, 1);
            RETURN;
        END;

        UPDATE dbo.ReportHeaderSettings
        SET
            CompanyName = @CompanyName,
            SystemName = @SystemName,
            ReportHeaderTitle = @ReportHeaderTitle,
            AddressLine = @AddressLine,
            PhoneNumber = @PhoneNumber,
            EmailAddress = @EmailAddress,
            FooterText = @FooterText,

            LogoImage =
                CASE
                    WHEN @ClearLogo = 1 THEN NULL
                    WHEN @LogoImage IS NOT NULL THEN @LogoImage
                    ELSE LogoImage
                END,

            HeaderImage =
                CASE
                    WHEN @ClearHeaderImage = 1 THEN NULL
                    WHEN @HeaderImage IS NOT NULL THEN @HeaderImage
                    ELSE HeaderImage
                END,

            LogoFileName =
                CASE
                    WHEN @ClearLogo = 1 THEN NULL
                    WHEN @LogoFileName IS NOT NULL THEN @LogoFileName
                    ELSE LogoFileName
                END,

            HeaderFileName =
                CASE
                    WHEN @ClearHeaderImage = 1 THEN NULL
                    WHEN @HeaderFileName IS NOT NULL THEN @HeaderFileName
                    ELSE HeaderFileName
                END,

            IsActive = 1,
            UpdatedAt = GETDATE()
        WHERE SettingId = @SettingId;

        UPDATE dbo.ReportHeaderSettings
        SET
            IsActive = 0,
            UpdatedAt = GETDATE()
        WHERE SettingId <> @SettingId
          AND IsActive = 1;
    END;
END
GO

/* ============================================================
   Upgrade 09: Version Tracking
   ============================================================ */

IF OBJECT_ID(N'dbo.DatabaseVersion', N'U') IS NOT NULL
BEGIN
    IF NOT EXISTS
    (
        SELECT 1
        FROM dbo.DatabaseVersion
        WHERE VersionNo = 8
    )
    BEGIN
        INSERT INTO dbo.DatabaseVersion
        (
            VersionNo,
            VersionName
        )
        VALUES
        (
            8,
            N'Upgrade secure users and report header settings'
        );
    END
END
GO
/* ============================================================
   Upgrade 10: Fix Transfer Logic In Reports
   Purpose:
   - Fix transfer display in item movement report
   - Add professional movement columns to transactions summary
   - Existing database upgrade only
   ============================================================ */

IF OBJECT_ID(N'dbo.usp_Report_ItemMovementWithOpeningBalance', N'P') IS NULL
BEGIN
    EXEC(N'
CREATE PROCEDURE dbo.usp_Report_ItemMovementWithOpeningBalance
AS
BEGIN
    SET NOCOUNT ON;
END
');
END
GO

ALTER PROCEDURE dbo.usp_Report_ItemMovementWithOpeningBalance
(
    @ItemId      INT,
    @StoreId     INT = NULL,
    @DateFrom    DATE,
    @DateTo      DATE
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @ItemId IS NULL OR @ItemId <= 0
    BEGIN
        RAISERROR(N'يجب تحديد الصنف.', 16, 1);
        RETURN;
    END;

    IF @DateFrom IS NULL OR @DateTo IS NULL
    BEGIN
        RAISERROR(N'يجب تحديد تاريخ البداية والنهاية.', 16, 1);
        RETURN;
    END;

    IF @DateFrom > @DateTo
    BEGIN
        RAISERROR(N'تاريخ البداية لا يمكن أن يكون أكبر من تاريخ النهاية.', 16, 1);
        RETURN;
    END;

    DECLARE @OpeningBalance DECIMAL(18,3);

    SELECT
        @OpeningBalance =
        ISNULL(SUM(
            CASE
                WHEN T.TransType = N'IN'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.ToStoreId = @StoreId)
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'OUT'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.FromStoreId = @StoreId)
                    THEN -TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.ToStoreId = @StoreId
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.FromStoreId = @StoreId
                    THEN -TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND (@StoreId IS NULL OR @StoreId = 0)
                    THEN 0

                ELSE 0
            END
        ), 0)
    FROM dbo.TransactionLines TL
    INNER JOIN dbo.Transactions T ON T.TransId = TL.TransId
    WHERE TL.ItemId = @ItemId
      AND T.TransDate < @DateFrom
      AND T.IsCancelled = 0
      AND
      (
          @StoreId IS NULL
          OR @StoreId = 0
          OR T.FromStoreId = @StoreId
          OR T.ToStoreId = @StoreId
      );

    ;WITH PeriodLines AS
    (
        SELECT
            T.TransId,
            TL.LineId,
            T.TransNo,

            CASE T.TransType
                WHEN N'IN' THEN N'قبض'
                WHEN N'OUT' THEN N'صرف'
                WHEN N'TRANSFER' THEN N'تحويل'
                ELSE T.TransType
            END AS TransTypeName,

            T.TransType,
            T.TransDate,

            T.FromStoreId,
            ISNULL(FSP.StorePath, N'') AS FromStorePath,

            T.ToStoreId,
            ISNULL(TSP.StorePath, N'') AS ToStorePath,

            I.ItemId,
            I.ItemCode,
            I.ItemName,
            TL.UnitId,
            U.UnitName,

            TL.Quantity,
            TL.ConversionFactor,
            TL.BaseQuantity,

            CASE
                WHEN T.TransType = N'IN'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.ToStoreId = @StoreId)
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.ToStoreId = @StoreId
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND (@StoreId IS NULL OR @StoreId = 0)
                    THEN TL.BaseQuantity

                ELSE CAST(0 AS DECIMAL(18,3))
            END AS InQuantity,

            CASE
                WHEN T.TransType = N'OUT'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.FromStoreId = @StoreId)
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.FromStoreId = @StoreId
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND (@StoreId IS NULL OR @StoreId = 0)
                    THEN TL.BaseQuantity

                ELSE CAST(0 AS DECIMAL(18,3))
            END AS OutQuantity,

            CASE
                WHEN T.TransType = N'IN'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.ToStoreId = @StoreId)
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'OUT'
                     AND (@StoreId IS NULL OR @StoreId = 0 OR T.FromStoreId = @StoreId)
                    THEN -TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.ToStoreId = @StoreId
                    THEN TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.FromStoreId = @StoreId
                    THEN -TL.BaseQuantity

                WHEN T.TransType = N'TRANSFER'
                     AND (@StoreId IS NULL OR @StoreId = 0)
                    THEN 0

                ELSE 0
            END AS DeltaQuantity,

            T.OrderedBy,

            CASE
                WHEN T.TransType = N'TRANSFER'
                     AND (@StoreId IS NULL OR @StoreId = 0)
                    THEN N'تحويل داخلي من: ' + ISNULL(FSP.StorePath, N'') + N' إلى: ' + ISNULL(TSP.StorePath, N'')

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.FromStoreId = @StoreId
                    THEN N'تحويل صادر إلى: ' + ISNULL(TSP.StorePath, N'')

                WHEN T.TransType = N'TRANSFER'
                     AND @StoreId IS NOT NULL
                     AND @StoreId > 0
                     AND T.ToStoreId = @StoreId
                    THEN N'تحويل وارد من: ' + ISNULL(FSP.StorePath, N'')

                ELSE T.Notes
            END AS Notes,

            T.IsCancelled,
            CAST(0 AS BIT) AS IsOpeningRow,
            CAST(1 AS INT) AS RowSort
        FROM dbo.TransactionLines TL
        INNER JOIN dbo.Transactions T ON T.TransId = TL.TransId
        INNER JOIN dbo.Items I ON I.ItemId = TL.ItemId
        INNER JOIN dbo.Units U ON U.UnitId = TL.UnitId
        LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
        LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
        WHERE TL.ItemId = @ItemId
          AND T.TransDate >= @DateFrom
          AND T.TransDate <= @DateTo
          AND T.IsCancelled = 0
          AND
          (
              @StoreId IS NULL
              OR @StoreId = 0
              OR T.FromStoreId = @StoreId
              OR T.ToStoreId = @StoreId
          )
    ),
    ReportRows AS
    (
        SELECT
            CAST(0 AS INT) AS TransId,
            CAST(0 AS INT) AS LineId,
            N'رصيد أول المدة' AS TransNo,
            N'رصيد افتتاحي' AS TransTypeName,
            N'OPENING' AS TransType,
            @DateFrom AS TransDate,

            CAST(NULL AS INT) AS FromStoreId,
            N'' AS FromStorePath,

            CAST(NULL AS INT) AS ToStoreId,
            N'' AS ToStorePath,

            I.ItemId,
            I.ItemCode,
            I.ItemName,
            I.UnitId,
            U.UnitName,

            CAST(0 AS DECIMAL(18,3)) AS Quantity,
            CAST(1 AS DECIMAL(18,3)) AS ConversionFactor,
            CAST(0 AS DECIMAL(18,3)) AS BaseQuantity,
            CAST(0 AS DECIMAL(18,3)) AS InQuantity,
            CAST(0 AS DECIMAL(18,3)) AS OutQuantity,
            @OpeningBalance AS DeltaQuantity,

            N'' AS OrderedBy,
            N'رصيد قبل تاريخ البداية' AS Notes,
            CAST(0 AS BIT) AS IsCancelled,
            CAST(1 AS BIT) AS IsOpeningRow,
            CAST(0 AS INT) AS RowSort
        FROM dbo.Items I
        INNER JOIN dbo.Units U ON U.UnitId = I.UnitId
        WHERE I.ItemId = @ItemId

        UNION ALL

        SELECT
            PL.TransId,
            PL.LineId,
            PL.TransNo,
            PL.TransTypeName,
            PL.TransType,
            PL.TransDate,

            PL.FromStoreId,
            PL.FromStorePath,

            PL.ToStoreId,
            PL.ToStorePath,

            PL.ItemId,
            PL.ItemCode,
            PL.ItemName,
            PL.UnitId,
            PL.UnitName,

            PL.Quantity,
            PL.ConversionFactor,
            PL.BaseQuantity,
            PL.InQuantity,
            PL.OutQuantity,
            PL.DeltaQuantity,

            PL.OrderedBy,
            PL.Notes,
            PL.IsCancelled,
            PL.IsOpeningRow,
            PL.RowSort
        FROM PeriodLines PL
    )
    SELECT
        R.TransId,
        R.LineId,
        R.TransNo,
        R.TransTypeName,
        R.TransType,
        R.TransDate,

        R.FromStoreId,
        R.FromStorePath,

        R.ToStoreId,
        R.ToStorePath,

        R.ItemId,
        R.ItemCode,
        R.ItemName,
        R.UnitId,
        R.UnitName,

        R.Quantity,
        R.ConversionFactor,
        R.BaseQuantity,
        R.InQuantity,
        R.OutQuantity,

        CAST(
            SUM(R.DeltaQuantity) OVER
            (
                PARTITION BY R.ItemId
                ORDER BY R.RowSort, R.TransDate, R.TransId, R.LineId
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            )
        AS DECIMAL(18,3)) AS RunningBalance,

        R.OrderedBy,
        R.Notes,
        R.IsCancelled,
        R.IsOpeningRow
    FROM ReportRows R
    ORDER BY
        R.ItemName,
        R.ItemCode,
        R.RowSort,
        R.TransDate,
        R.TransId,
        R.LineId;
END;
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NULL
BEGIN
    EXEC(N'
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
AS
BEGIN
    SET NOCOUNT ON;
END
');
END
GO

ALTER PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom      DATE,
    @DateTo        DATE,
    @TransType     NVARCHAR(10) = N'ALL',
    @PageNumber    INT = 1,
    @PageSize      INT = 200
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @DateFrom IS NULL OR @DateTo IS NULL
    BEGIN
        RAISERROR(N'يجب تحديد تاريخ البداية والنهاية.', 16, 1);
        RETURN;
    END;

    IF @DateFrom > @DateTo
    BEGIN
        RAISERROR(N'تاريخ البداية لا يمكن أن يكون أكبر من تاريخ النهاية.', 16, 1);
        RETURN;
    END;

    SET @TransType = UPPER(LTRIM(RTRIM(ISNULL(@TransType, N'ALL'))));

    IF @PageNumber IS NULL OR @PageNumber < 1
        SET @PageNumber = 1;

    IF @PageSize IS NULL OR @PageSize < 1
        SET @PageSize = 200;

    IF @PageSize > 1000
        SET @PageSize = 1000;

    DECLARE @Offset INT;
    SET @Offset = (@PageNumber - 1) * @PageSize;

    ;WITH SummaryData AS
    (
        SELECT
            T.TransId,
            T.TransNo,

            CASE T.TransType
                WHEN N'IN' THEN N'قبض'
                WHEN N'OUT' THEN N'صرف'
                WHEN N'TRANSFER' THEN N'تحويل'
                ELSE T.TransType
            END AS TransTypeName,

            T.TransType,
            T.TransDate,

            ISNULL(FSP.StorePath, N'') AS FromStorePath,
            ISNULL(TSP.StorePath, N'') AS ToStorePath,

            T.OrderedBy,

            CASE
                WHEN T.TransType = N'TRANSFER'
                    THEN N'تحويل داخلي من: ' + ISNULL(FSP.StorePath, N'') + N' إلى: ' + ISNULL(TSP.StorePath, N'')
                ELSE T.Notes
            END AS Notes,

            T.IsCancelled,

            CASE
                WHEN T.IsCancelled = 1 THEN N'ملغاة'
                ELSE N'نشطة'
            END AS StatusText,

            COUNT(TL.LineId) AS LinesCount,

            CAST(ISNULL(SUM(TL.BaseQuantity), 0) AS DECIMAL(18,3)) AS TotalBaseQuantity,

            CAST(ISNULL(SUM(
                CASE
                    WHEN T.TransType = N'IN' THEN TL.BaseQuantity
                    ELSE 0
                END
            ), 0) AS DECIMAL(18,3)) AS InQuantity,

            CAST(ISNULL(SUM(
                CASE
                    WHEN T.TransType = N'OUT' THEN TL.BaseQuantity
                    ELSE 0
                END
            ), 0) AS DECIMAL(18,3)) AS OutQuantity,

            CAST(ISNULL(SUM(
                CASE
                    WHEN T.TransType = N'TRANSFER' THEN TL.BaseQuantity
                    ELSE 0
                END
            ), 0) AS DECIMAL(18,3)) AS TransferInQuantity,

            CAST(ISNULL(SUM(
                CASE
                    WHEN T.TransType = N'TRANSFER' THEN TL.BaseQuantity
                    ELSE 0
                END
            ), 0) AS DECIMAL(18,3)) AS TransferOutQuantity,

            CAST(ISNULL(SUM(
                CASE
                    WHEN T.TransType = N'IN' THEN TL.BaseQuantity
                    WHEN T.TransType = N'OUT' THEN -TL.BaseQuantity
                    WHEN T.TransType = N'TRANSFER' THEN 0
                    ELSE 0
                END
            ), 0) AS DECIMAL(18,3)) AS NetQuantity

        FROM dbo.Transactions T
        LEFT JOIN dbo.TransactionLines TL ON TL.TransId = T.TransId
        LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
        LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
        WHERE T.TransDate >= @DateFrom
          AND T.TransDate <= @DateTo
          AND (@TransType = N'ALL' OR T.TransType = @TransType)
        GROUP BY
            T.TransId,
            T.TransNo,
            T.TransType,
            T.TransDate,
            FSP.StorePath,
            TSP.StorePath,
            T.OrderedBy,
            T.Notes,
            T.IsCancelled
    )
    SELECT
        TransId,
        TransNo,
        TransTypeName,
        TransType,
        TransDate,
        FromStorePath,
        ToStorePath,
        OrderedBy,
        Notes,
        IsCancelled,
        StatusText,
        LinesCount,
        TotalBaseQuantity,

        InQuantity,
        OutQuantity,
        TransferInQuantity,
        TransferOutQuantity,
        NetQuantity
    FROM SummaryData
    ORDER BY
        TransDate DESC,
        TransId DESC
    OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY;
END;
GO

IF OBJECT_ID(N'dbo.DatabaseVersion', N'U') IS NOT NULL
BEGIN
    IF NOT EXISTS
    (
        SELECT 1
        FROM dbo.DatabaseVersion
        WHERE VersionNo = 10
    )
    BEGIN
        INSERT INTO dbo.DatabaseVersion
        (
            VersionNo,
            VersionName
        )
        VALUES
        (
            10,
            N'Fix transfer logic in reports'
        );
    END
END
GO
PRINT N'008_UpgradeScripts.sql completed successfully.';
GO

/* ===== END 008_UpgradeScripts.sql ===== */



/* ===== BEGIN 020_TransactionExtendedFields.sql ===== */


PRINT N'Applying 020_TransactionExtendedFields.sql...';
GO
USE [LocalInventoryDB]
GO

IF OBJECT_ID(N'dbo.TransactionDirectors', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TransactionDirectors
    (
        DirectorId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_TransactionDirectors PRIMARY KEY,
        DirectorName NVARCHAR(200) NOT NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_TransactionDirectors_IsActive DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_TransactionDirectors_CreatedAt DEFAULT (GETDATE()),
        CONSTRAINT UQ_TransactionDirectors_DirectorName UNIQUE (DirectorName)
    );
END
GO

IF OBJECT_ID(N'dbo.DirectedEntities', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.DirectedEntities
    (
        EntityId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_DirectedEntities PRIMARY KEY,
        EntityName NVARCHAR(200) NOT NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_DirectedEntities_IsActive DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_DirectedEntities_CreatedAt DEFAULT (GETDATE()),
        CONSTRAINT UQ_DirectedEntities_EntityName UNIQUE (EntityName)
    );
END
GO

IF OBJECT_ID(N'dbo.Drivers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Drivers
    (
        DriverId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Drivers PRIMARY KEY,
        DriverName NVARCHAR(200) NOT NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_Drivers_IsActive DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_Drivers_CreatedAt DEFAULT (GETDATE()),
        CONSTRAINT UQ_Drivers_DriverName UNIQUE (DriverName)
    );
END
GO

IF OBJECT_ID(N'dbo.Sectors', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Sectors
    (
        SectorId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Sectors PRIMARY KEY,
        SectorName NVARCHAR(200) NOT NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_Sectors_IsActive DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_Sectors_CreatedAt DEFAULT (GETDATE()),
        CONSTRAINT UQ_Sectors_SectorName UNIQUE (SectorName)
    );
END
GO

IF OBJECT_ID(N'dbo.Vehicles', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Vehicles
    (
        VehicleId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Vehicles PRIMARY KEY,
        UniqueNo NVARCHAR(100) NOT NULL,
        VehicleType NVARCHAR(150) NULL,
        Model NVARCHAR(150) NULL,
        Color NVARCHAR(100) NULL,
        ManufactureYear INT NULL,
        IsActive BIT NOT NULL CONSTRAINT DF_Vehicles_IsActive DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_Vehicles_CreatedAt DEFAULT (GETDATE()),
        CONSTRAINT UQ_Vehicles_UniqueNo UNIQUE (UniqueNo)
    );
END
GO

IF COL_LENGTH('dbo.Transactions', 'DirectorId') IS NULL ALTER TABLE dbo.Transactions ADD DirectorId INT NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'DirectedEntityId') IS NULL ALTER TABLE dbo.Transactions ADD DirectedEntityId INT NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'DriverId') IS NULL ALTER TABLE dbo.Transactions ADD DriverId INT NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'SectorId') IS NULL ALTER TABLE dbo.Transactions ADD SectorId INT NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'VehicleId') IS NULL ALTER TABLE dbo.Transactions ADD VehicleId INT NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'CurrentMeter') IS NULL ALTER TABLE dbo.Transactions ADD CurrentMeter DECIMAL(18,2) NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'NextMeter') IS NULL ALTER TABLE dbo.Transactions ADD NextMeter DECIMAL(18,2) NULL;
GO
IF COL_LENGTH('dbo.Transactions', 'IsOilChange') IS NULL ALTER TABLE dbo.Transactions ADD IsOilChange BIT NOT NULL CONSTRAINT DF_Transactions_IsOilChange DEFAULT (0);
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_Transactions_TransactionDirectors')
    ALTER TABLE dbo.Transactions ADD CONSTRAINT FK_Transactions_TransactionDirectors FOREIGN KEY (DirectorId) REFERENCES dbo.TransactionDirectors(DirectorId);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_Transactions_DirectedEntities')
    ALTER TABLE dbo.Transactions ADD CONSTRAINT FK_Transactions_DirectedEntities FOREIGN KEY (DirectedEntityId) REFERENCES dbo.DirectedEntities(EntityId);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_Transactions_Drivers')
    ALTER TABLE dbo.Transactions ADD CONSTRAINT FK_Transactions_Drivers FOREIGN KEY (DriverId) REFERENCES dbo.Drivers(DriverId);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_Transactions_Sectors')
    ALTER TABLE dbo.Transactions ADD CONSTRAINT FK_Transactions_Sectors FOREIGN KEY (SectorId) REFERENCES dbo.Sectors(SectorId);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_Transactions_Vehicles')
    ALTER TABLE dbo.Transactions ADD CONSTRAINT FK_Transactions_Vehicles FOREIGN KEY (VehicleId) REFERENCES dbo.Vehicles(VehicleId);
GO

INSERT INTO dbo.TransactionDirectors (DirectorName)
SELECT DISTINCT LTRIM(RTRIM(T.OrderedBy))
FROM dbo.Transactions T
WHERE NULLIF(LTRIM(RTRIM(ISNULL(T.OrderedBy, N''))), N'') IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM dbo.TransactionDirectors D WHERE D.DirectorName = LTRIM(RTRIM(T.OrderedBy)));
GO

UPDATE T
SET DirectorId = D.DirectorId
FROM dbo.Transactions T
INNER JOIN dbo.TransactionDirectors D ON D.DirectorName = LTRIM(RTRIM(T.OrderedBy))
WHERE T.DirectorId IS NULL
  AND NULLIF(LTRIM(RTRIM(ISNULL(T.OrderedBy, N''))), N'') IS NOT NULL;
GO

IF OBJECT_ID(N'dbo.usp_QuickAddTransactionDirector', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_QuickAddTransactionDirector;
GO
CREATE PROCEDURE dbo.usp_QuickAddTransactionDirector @DirectorName NVARCHAR(200) AS
BEGIN
 SET NOCOUNT ON; SET @DirectorName = NULLIF(LTRIM(RTRIM(ISNULL(@DirectorName,N''))),N''); IF @DirectorName IS NULL BEGIN RAISERROR(N'اسم الموجّه مطلوب.',16,1); RETURN; END;
 DECLARE @Id INT; SELECT @Id=DirectorId FROM dbo.TransactionDirectors WHERE DirectorName=@DirectorName;
 IF @Id IS NULL BEGIN INSERT INTO dbo.TransactionDirectors(DirectorName) VALUES(@DirectorName); SET @Id=SCOPE_IDENTITY(); END ELSE UPDATE dbo.TransactionDirectors SET IsActive=1 WHERE DirectorId=@Id;
 SELECT @Id AS DirectorId;
END
GO
IF OBJECT_ID(N'dbo.usp_QuickAddDirectedEntity', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_QuickAddDirectedEntity;
GO
CREATE PROCEDURE dbo.usp_QuickAddDirectedEntity @EntityName NVARCHAR(200) AS
BEGIN
 SET NOCOUNT ON; SET @EntityName = NULLIF(LTRIM(RTRIM(ISNULL(@EntityName,N''))),N''); IF @EntityName IS NULL BEGIN RAISERROR(N'اسم الجهة مطلوب.',16,1); RETURN; END;
 DECLARE @Id INT; SELECT @Id=EntityId FROM dbo.DirectedEntities WHERE EntityName=@EntityName;
 IF @Id IS NULL BEGIN INSERT INTO dbo.DirectedEntities(EntityName) VALUES(@EntityName); SET @Id=SCOPE_IDENTITY(); END ELSE UPDATE dbo.DirectedEntities SET IsActive=1 WHERE EntityId=@Id;
 SELECT @Id AS EntityId;
END
GO
IF OBJECT_ID(N'dbo.usp_QuickAddDriver', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_QuickAddDriver;
GO
CREATE PROCEDURE dbo.usp_QuickAddDriver @DriverName NVARCHAR(200) AS
BEGIN
 SET NOCOUNT ON; SET @DriverName = NULLIF(LTRIM(RTRIM(ISNULL(@DriverName,N''))),N''); IF @DriverName IS NULL BEGIN RAISERROR(N'اسم السائق مطلوب.',16,1); RETURN; END;
 DECLARE @Id INT; SELECT @Id=DriverId FROM dbo.Drivers WHERE DriverName=@DriverName;
 IF @Id IS NULL BEGIN INSERT INTO dbo.Drivers(DriverName) VALUES(@DriverName); SET @Id=SCOPE_IDENTITY(); END ELSE UPDATE dbo.Drivers SET IsActive=1 WHERE DriverId=@Id;
 SELECT @Id AS DriverId;
END
GO
IF OBJECT_ID(N'dbo.usp_QuickAddSector', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_QuickAddSector;
GO
CREATE PROCEDURE dbo.usp_QuickAddSector @SectorName NVARCHAR(200) AS
BEGIN
 SET NOCOUNT ON; SET @SectorName = NULLIF(LTRIM(RTRIM(ISNULL(@SectorName,N''))),N''); IF @SectorName IS NULL BEGIN RAISERROR(N'اسم القطاع مطلوب.',16,1); RETURN; END;
 DECLARE @Id INT; SELECT @Id=SectorId FROM dbo.Sectors WHERE SectorName=@SectorName;
 IF @Id IS NULL BEGIN INSERT INTO dbo.Sectors(SectorName) VALUES(@SectorName); SET @Id=SCOPE_IDENTITY(); END ELSE UPDATE dbo.Sectors SET IsActive=1 WHERE SectorId=@Id;
 SELECT @Id AS SectorId;
END
GO
IF OBJECT_ID(N'dbo.usp_QuickAddVehicle', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_QuickAddVehicle;
GO
CREATE PROCEDURE dbo.usp_QuickAddVehicle @UniqueNo NVARCHAR(100), @VehicleType NVARCHAR(150)=NULL, @Model NVARCHAR(150)=NULL, @Color NVARCHAR(100)=NULL, @ManufactureYear INT=NULL AS
BEGIN
 SET NOCOUNT ON; SET @UniqueNo = NULLIF(LTRIM(RTRIM(ISNULL(@UniqueNo,N''))),N''); IF @UniqueNo IS NULL BEGIN RAISERROR(N'الرقم المميز مطلوب.',16,1); RETURN; END;
 SET @VehicleType=NULLIF(LTRIM(RTRIM(ISNULL(@VehicleType,N''))),N''); SET @Model=NULLIF(LTRIM(RTRIM(ISNULL(@Model,N''))),N''); SET @Color=NULLIF(LTRIM(RTRIM(ISNULL(@Color,N''))),N'');
 DECLARE @Id INT; SELECT @Id=VehicleId FROM dbo.Vehicles WHERE UniqueNo=@UniqueNo;
 IF @Id IS NULL BEGIN INSERT INTO dbo.Vehicles(UniqueNo,VehicleType,Model,Color,ManufactureYear) VALUES(@UniqueNo,@VehicleType,@Model,@Color,@ManufactureYear); SET @Id=SCOPE_IDENTITY(); END
 ELSE UPDATE dbo.Vehicles SET IsActive=1, VehicleType=COALESCE(@VehicleType,VehicleType), Model=COALESCE(@Model,Model), Color=COALESCE(@Color,Color), ManufactureYear=COALESCE(@ManufactureYear,ManufactureYear) WHERE VehicleId=@Id;
 SELECT @Id AS VehicleId;
END
GO
IF OBJECT_ID(N'dbo.usp_SaveInventoryTransaction', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_SaveInventoryTransaction;
GO

CREATE PROCEDURE dbo.usp_SaveInventoryTransaction
(
    @TransId             INT OUTPUT,
    @TransNo             NVARCHAR(50) = NULL,
    @TransType           NVARCHAR(10),
    @FromStoreId         INT = NULL,
    @ToStoreId           INT = NULL,
    @TransDate           DATE,
    @OrderedBy           NVARCHAR(200) = NULL,
    @DirectorId          INT = NULL,
    @DirectedEntityId    INT = NULL,
    @DriverId            INT = NULL,
    @SectorId            INT = NULL,
    @VehicleId           INT = NULL,
    @IsOilChange         BIT = 0,
    @CurrentMeter        DECIMAL(18,2) = NULL,
    @NextMeter           DECIMAL(18,2) = NULL,
    @Notes               NVARCHAR(MAX) = NULL,
    @UserId              INT,
    @Lines               dbo.TransactionLineTVP READONLY,
    @Attachments         dbo.TransactionAttachmentTVP READONLY,
    @AttachmentMode      INT = 0
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    /*
       AttachmentMode:
       0 = Keep existing attachments, add received attachments if any
       1 = Keep existing attachments only
       2 = Delete all existing attachments
       3 = Replace all attachments with received attachments
    */

    BEGIN TRY

        SET @TransType = UPPER(LTRIM(RTRIM(ISNULL(@TransType, N''))));
        SET @TransNo = NULLIF(LTRIM(RTRIM(ISNULL(@TransNo, N''))), N'');
        SET @OrderedBy = NULLIF(LTRIM(RTRIM(ISNULL(@OrderedBy, N''))), N'');
        IF @TransType <> N'OUT'
        BEGIN
            SET @DriverId = NULL;
            SET @SectorId = NULL;
            SET @VehicleId = NULL;
            SET @IsOilChange = 0;
            SET @CurrentMeter = NULL;
            SET @NextMeter = NULL;
        END;

        IF @TransType NOT IN (N'IN', N'OUT', N'TRANSFER')
        BEGIN
            RAISERROR(N'نوع الحركة غير صحيح.', 16, 1);
            RETURN;
        END;

        IF @TransDate IS NULL
        BEGIN
            RAISERROR(N'تاريخ الحركة مطلوب.', 16, 1);
            RETURN;
        END;

        IF @UserId IS NULL OR NOT EXISTS
        (
            SELECT 1
            FROM dbo.Users
            WHERE UserId = @UserId
              AND IsActive = 1
        )
        BEGIN
            RAISERROR(N'المستخدم غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF NOT EXISTS (SELECT 1 FROM @Lines)
        BEGIN
            RAISERROR(N'يجب إدخال صنف واحد على الأقل.', 16, 1);
            RETURN;
        END;

        IF EXISTS
        (
            SELECT 1
            FROM @Lines
            WHERE ItemId IS NULL
               OR ItemId <= 0
               OR UnitId IS NULL
               OR UnitId <= 0
               OR Quantity IS NULL
               OR Quantity <= 0
        )
        BEGIN
            RAISERROR(N'يوجد سطر صنف غير مكتمل أو كمية غير صحيحة.', 16, 1);
            RETURN;
        END;

        IF @TransType = N'IN'
        BEGIN
            IF @ToStoreId IS NULL OR @ToStoreId <= 0
            BEGIN
                RAISERROR(N'يجب تحديد مخزن الاستلام في حركة القبض.', 16, 1);
                RETURN;
            END;

            SET @FromStoreId = NULL;
        END;

        IF @TransType = N'OUT'
        BEGIN
            IF @FromStoreId IS NULL OR @FromStoreId <= 0
            BEGIN
                RAISERROR(N'يجب تحديد مخزن الصرف في حركة الصرف.', 16, 1);
                RETURN;
            END;

            SET @ToStoreId = NULL;
        END;

        IF @TransType = N'TRANSFER'
        BEGIN
            IF @FromStoreId IS NULL OR @FromStoreId <= 0
               OR @ToStoreId IS NULL OR @ToStoreId <= 0
            BEGIN
                RAISERROR(N'يجب تحديد مخزن المصدر ومخزن الوجهة في حركة التحويل.', 16, 1);
                RETURN;
            END;

            IF @FromStoreId = @ToStoreId
            BEGIN
                RAISERROR(N'لا يمكن التحويل إلى نفس المخزن.', 16, 1);
                RETURN;
            END;
        END;

        IF @FromStoreId IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM dbo.Stores WHERE StoreId = @FromStoreId AND IsActive = 1)
        BEGIN
            RAISERROR(N'مخزن المصدر غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF @ToStoreId IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM dbo.Stores WHERE StoreId = @ToStoreId AND IsActive = 1)
        BEGIN
            RAISERROR(N'مخزن الوجهة غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF EXISTS
        (
            SELECT 1
            FROM @Lines L
            LEFT JOIN dbo.Items I ON I.ItemId = L.ItemId AND I.IsActive = 1
            WHERE I.ItemId IS NULL
        )
        BEGIN
            RAISERROR(N'يوجد صنف غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF EXISTS
        (
            SELECT 1
            FROM @Lines L
            LEFT JOIN dbo.ItemUnits IU
                ON IU.ItemId = L.ItemId
               AND IU.UnitId = L.UnitId
               AND IU.IsActive = 1
            WHERE IU.ItemUnitId IS NULL
        )
        BEGIN
            RAISERROR(N'توجد وحدة غير معرفة للصنف أو غير نشطة.', 16, 1);
            RETURN;
        END;


        IF @DirectorId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.TransactionDirectors WHERE DirectorId = @DirectorId AND IsActive = 1)
        BEGIN
            RAISERROR(N'الموجّه غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF @DirectedEntityId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.DirectedEntities WHERE EntityId = @DirectedEntityId AND IsActive = 1)
        BEGIN
            RAISERROR(N'الجهة غير موجودة أو غير نشطة.', 16, 1);
            RETURN;
        END;

        IF @DriverId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Drivers WHERE DriverId = @DriverId AND IsActive = 1)
        BEGIN
            RAISERROR(N'السائق غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF @SectorId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Sectors WHERE SectorId = @SectorId AND IsActive = 1)
        BEGIN
            RAISERROR(N'القطاع غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        SET @IsOilChange = ISNULL(@IsOilChange, 0);

        IF @IsOilChange = 0
        BEGIN
            SET @CurrentMeter = NULL;
            SET @NextMeter = NULL;
        END

        IF @VehicleId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Vehicles WHERE VehicleId = @VehicleId AND IsActive = 1)
        BEGIN
            RAISERROR(N'الرقم المميز غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;
        IF @AttachmentMode NOT IN (0, 1, 2, 3)
            SET @AttachmentMode = 0;

        BEGIN TRANSACTION;

        DECLARE @IsEdit BIT;
        SET @IsEdit = CASE WHEN ISNULL(@TransId, 0) > 0 THEN 1 ELSE 0 END;

        DECLARE @OldTransType NVARCHAR(10);
        DECLARE @OldFromStoreId INT;
        DECLARE @OldToStoreId INT;
        DECLARE @OldIsCancelled BIT;
        DECLARE @OldTransNo NVARCHAR(50);

        IF @IsEdit = 1
        BEGIN
            SELECT
                @OldTransType = TransType,
                @OldFromStoreId = FromStoreId,
                @OldToStoreId = ToStoreId,
                @OldIsCancelled = IsCancelled,
                @OldTransNo = TransNo
            FROM dbo.Transactions WITH (UPDLOCK)
            WHERE TransId = @TransId;

            IF @OldTransType IS NULL
            BEGIN
                RAISERROR(N'الحركة غير موجودة.', 16, 1);
            END;

            IF @OldIsCancelled = 1
            BEGIN
                RAISERROR(N'لا يمكن تعديل حركة ملغاة.', 16, 1);
            END;

            /*
               Reverse old stock effect before saving new effect.
            */
            DECLARE @OldGroupedLines TABLE
            (
                ItemId INT NOT NULL PRIMARY KEY,
                BaseQuantity DECIMAL(18,3) NOT NULL
            );

            INSERT INTO @OldGroupedLines
            (
                ItemId,
                BaseQuantity
            )
            SELECT
                ItemId,
                SUM(BaseQuantity) AS BaseQuantity
            FROM dbo.TransactionLines
            WHERE TransId = @TransId
            GROUP BY ItemId;

            IF @OldTransType IN (N'OUT', N'TRANSFER')
            BEGIN
                UPDATE SB
                SET SB.Quantity = SB.Quantity + OGL.BaseQuantity
                FROM dbo.StockBalances SB
                INNER JOIN @OldGroupedLines OGL ON OGL.ItemId = SB.ItemId
                WHERE SB.StoreId = @OldFromStoreId;
            END;

            IF @OldTransType IN (N'IN', N'TRANSFER')
            BEGIN
                UPDATE SB
                SET SB.Quantity = SB.Quantity - OGL.BaseQuantity
                FROM dbo.StockBalances SB
                INNER JOIN @OldGroupedLines OGL ON OGL.ItemId = SB.ItemId
                WHERE SB.StoreId = @OldToStoreId;
            END;

            DELETE FROM dbo.TransactionLines
            WHERE TransId = @TransId;
        END;

        /*
           Generate transaction number if empty.
        */
        IF @TransNo IS NULL
        BEGIN
            DECLARE @Year INT;
            DECLARE @NextNumber INT;
            DECLARE @Prefix NVARCHAR(10);

            SET @Year = YEAR(@TransDate);

            SET @Prefix =
                CASE @TransType
                    WHEN N'IN' THEN N'IN'
                    WHEN N'OUT' THEN N'OUT'
                    WHEN N'TRANSFER' THEN N'TRF'
                    ELSE N'TRX'
                END;

            IF NOT EXISTS
            (
                SELECT 1
                FROM dbo.TransactionNumberCounters WITH (UPDLOCK, HOLDLOCK)
                WHERE TransYear = @Year
                  AND TransType = @TransType
            )
            BEGIN
                INSERT INTO dbo.TransactionNumberCounters
                (
                    TransYear,
                    TransType,
                    LastNumber
                )
                VALUES
                (
                    @Year,
                    @TransType,
                    0
                );
            END;

            UPDATE dbo.TransactionNumberCounters
            SET LastNumber = LastNumber + 1
            WHERE TransYear = @Year
              AND TransType = @TransType;

            SELECT
                @NextNumber = LastNumber
            FROM dbo.TransactionNumberCounters
            WHERE TransYear = @Year
              AND TransType = @TransType;

            SET @TransNo =
                @Prefix + N'-' +
                CONVERT(NVARCHAR(4), @Year) + N'-' +
                RIGHT(N'000000' + CONVERT(NVARCHAR(20), @NextNumber), 6);
        END;

        IF EXISTS
        (
            SELECT 1
            FROM dbo.Transactions
            WHERE TransNo = @TransNo
              AND TransId <> ISNULL(@TransId, 0)
        )
        BEGIN
            RAISERROR(N'رقم الحركة مستخدم مسبقاً.', 16, 1);
        END;

        IF @IsEdit = 0
        BEGIN
            INSERT INTO dbo.Transactions
            (
                TransNo,
                TransType,
                FromStoreId,
                ToStoreId,
                TransDate,
                OrderedBy,
                DirectorId,
                DirectedEntityId,
                DriverId,
                SectorId,
                VehicleId,
                IsOilChange,
                CurrentMeter,
                NextMeter,
                Notes,
                IsCancelled,
                CreatedBy,
                CreatedAt
            )
            VALUES
            (
                @TransNo,
                @TransType,
                @FromStoreId,
                @ToStoreId,
                @TransDate,
                @OrderedBy,
                @DirectorId,
                @DirectedEntityId,
                @DriverId,
                @SectorId,
                @VehicleId,
                @IsOilChange,
                @CurrentMeter,
                @NextMeter,
                @Notes,
                0,
                @UserId,
                GETDATE()
            );

            SET @TransId = SCOPE_IDENTITY();
        END
        ELSE
        BEGIN
            UPDATE dbo.Transactions
            SET
                TransNo = @TransNo,
                TransType = @TransType,
                FromStoreId = @FromStoreId,
                ToStoreId = @ToStoreId,
                TransDate = @TransDate,
                OrderedBy = @OrderedBy,
                DirectorId = @DirectorId,
                DirectedEntityId = @DirectedEntityId,
                DriverId = @DriverId,
                SectorId = @SectorId,
                VehicleId = @VehicleId,
                IsOilChange = @IsOilChange,
                CurrentMeter = @CurrentMeter,
                NextMeter = @NextMeter,
                Notes = @Notes,
                ModifiedBy = @UserId,
                ModifiedAt = GETDATE()
            WHERE TransId = @TransId;
        END;

        /*
           Insert new lines with conversion factors.
        */
        INSERT INTO dbo.TransactionLines
        (
            TransId,
            ItemId,
            Quantity,
            UnitId,
            ConversionFactor,
            BaseQuantity
        )
        SELECT
            @TransId,
            L.ItemId,
            L.Quantity,
            L.UnitId,
            IU.ConversionFactor,
            CAST(L.Quantity * IU.ConversionFactor AS DECIMAL(18,3)) AS BaseQuantity
        FROM @Lines L
        INNER JOIN dbo.ItemUnits IU
            ON IU.ItemId = L.ItemId
           AND IU.UnitId = L.UnitId
           AND IU.IsActive = 1;

        /*
           Make sure stock rows exist before updates.
        */
        IF @TransType IN (N'OUT', N'TRANSFER')
        BEGIN
            INSERT INTO dbo.StockBalances
            (
                StoreId,
                ItemId,
                Quantity
            )
            SELECT DISTINCT
                @FromStoreId,
                TL.ItemId,
                0
            FROM dbo.TransactionLines TL
            WHERE TL.TransId = @TransId
              AND NOT EXISTS
              (
                  SELECT 1
                  FROM dbo.StockBalances SB
                  WHERE SB.StoreId = @FromStoreId
                    AND SB.ItemId = TL.ItemId
              );
        END;

        IF @TransType IN (N'IN', N'TRANSFER')
        BEGIN
            INSERT INTO dbo.StockBalances
            (
                StoreId,
                ItemId,
                Quantity
            )
            SELECT DISTINCT
                @ToStoreId,
                TL.ItemId,
                0
            FROM dbo.TransactionLines TL
            WHERE TL.TransId = @TransId
              AND NOT EXISTS
              (
                  SELECT 1
                  FROM dbo.StockBalances SB
                  WHERE SB.StoreId = @ToStoreId
                    AND SB.ItemId = TL.ItemId
              );
        END;

        DECLARE @NewGroupedLines TABLE
        (
            ItemId INT NOT NULL PRIMARY KEY,
            BaseQuantity DECIMAL(18,3) NOT NULL
        );

        INSERT INTO @NewGroupedLines
        (
            ItemId,
            BaseQuantity
        )
        SELECT
            ItemId,
            SUM(BaseQuantity) AS BaseQuantity
        FROM dbo.TransactionLines
        WHERE TransId = @TransId
        GROUP BY ItemId;

        IF @TransType IN (N'OUT', N'TRANSFER')
        BEGIN
            UPDATE SB
            SET SB.Quantity = SB.Quantity - NGL.BaseQuantity
            FROM dbo.StockBalances SB
            INNER JOIN @NewGroupedLines NGL ON NGL.ItemId = SB.ItemId
            WHERE SB.StoreId = @FromStoreId;
        END;

        IF @TransType IN (N'IN', N'TRANSFER')
        BEGIN
            UPDATE SB
            SET SB.Quantity = SB.Quantity + NGL.BaseQuantity
            FROM dbo.StockBalances SB
            INNER JOIN @NewGroupedLines NGL ON NGL.ItemId = SB.ItemId
            WHERE SB.StoreId = @ToStoreId;
        END;

        /*
           Attachments handling.
        */
        IF @AttachmentMode = 2
        BEGIN
            DELETE FROM dbo.TransactionAttachments
            WHERE TransId = @TransId;
        END
        ELSE IF @AttachmentMode = 3
        BEGIN
            DELETE FROM dbo.TransactionAttachments
            WHERE TransId = @TransId;

            INSERT INTO dbo.TransactionAttachments
            (
                TransId,
                FileName,
                FileExtension,
                FileData,
                UploadedBy,
                UploadedAt
            )
            SELECT
                @TransId,
                FileName,
                FileExtension,
                FileData,
                @UserId,
                GETDATE()
            FROM @Attachments;
        END
        ELSE IF @AttachmentMode = 0 AND EXISTS (SELECT 1 FROM @Attachments)
        BEGIN
            INSERT INTO dbo.TransactionAttachments
            (
                TransId,
                FileName,
                FileExtension,
                FileData,
                UploadedBy,
                UploadedAt
            )
            SELECT
                @TransId,
                FileName,
                FileExtension,
                FileData,
                @UserId,
                GETDATE()
            FROM @Attachments;
        END;

        INSERT INTO dbo.AuditLog
        (
            EntityName,
            EntityId,
            ActionType,
            ActionDescription,
            PerformedBy
        )
        VALUES
        (
            N'Transactions',
            @TransId,
            CASE WHEN @IsEdit = 1 THEN N'UPDATE' ELSE N'INSERT' END,
            CASE WHEN @IsEdit = 1
                 THEN N'تعديل حركة مخزنية رقم: ' + @TransNo
                 ELSE N'إضافة حركة مخزنية رقم: ' + @TransNo
            END,
            @UserId
        );

        COMMIT TRANSACTION;

        SELECT
            @TransId AS TransId,
            @TransNo AS TransNo;

    END TRY
    BEGIN CATCH

        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;

        DECLARE
            @ErrMsg NVARCHAR(4000),
            @ErrSeverity INT,
            @ErrState INT;

        SELECT
            @ErrMsg = ERROR_MESSAGE(),
            @ErrSeverity = ERROR_SEVERITY(),
            @ErrState = ERROR_STATE();

        IF @ErrMsg LIKE N'%CK_StockBalances_Quantity_NonNegative%'
        BEGIN
            RAISERROR(N'لا يمكن تنفيذ العملية لأن الرصيد سيصبح سالباً. يرجى مراجعة الكميات أو المخازن.', 16, 1);
            RETURN;
        END;

        IF @ErrMsg LIKE N'%UQ_Transactions_TransNo%'
        BEGIN
            RAISERROR(N'رقم الحركة مستخدم مسبقاً.', 16, 1);
            RETURN;
        END;

        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);

    END CATCH;
END;
GO


IF OBJECT_ID(N'dbo.vw_TransactionSummaryDetailed', N'V') IS NOT NULL DROP VIEW dbo.vw_TransactionSummaryDetailed;
GO
CREATE VIEW dbo.vw_TransactionSummaryDetailed
AS
SELECT
    T.TransId, T.TransNo, T.TransType,
    CASE T.TransType WHEN N'IN' THEN N'قبض' WHEN N'OUT' THEN N'صرف' WHEN N'TRANSFER' THEN N'تحويل' ELSE T.TransType END AS TransTypeName,
    T.TransDate, T.FromStoreId, FSP.StorePath AS FromStorePath, T.ToStoreId, TSP.StorePath AS ToStorePath,
    T.OrderedBy, T.DirectorId, TD.DirectorName,
    COALESCE(TD.DirectorName, T.OrderedBy) AS DisplayDirectorName,
    T.DirectedEntityId, DE.EntityName AS DirectedEntityName,
    T.DriverId, DR.DriverName, T.SectorId, S.SectorName,
    T.VehicleId, V.UniqueNo AS VehicleUniqueNo, V.VehicleType, V.Model, V.Color, V.ManufactureYear,
    T.IsOilChange, T.CurrentMeter, T.NextMeter,
    T.Notes, T.IsCancelled, CASE WHEN T.IsCancelled = 1 THEN N'ملغاة' ELSE N'نشطة' END AS StatusText,
    T.CreatedBy, CU.FullName AS CreatedByName, T.CreatedAt, T.ModifiedBy, MU.FullName AS ModifiedByName, T.ModifiedAt,
    COUNT(L.LineId) AS LinesCount,
    ISNULL(SUM(L.Quantity), 0) AS TotalQuantity,
    ISNULL(SUM(L.BaseQuantity), 0) AS TotalBaseQuantity,
    (SELECT COUNT(1) FROM dbo.TransactionAttachments A WHERE A.TransId = T.TransId) AS AttachmentsCount
FROM dbo.Transactions T
LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
LEFT JOIN dbo.TransactionDirectors TD ON TD.DirectorId = T.DirectorId
LEFT JOIN dbo.DirectedEntities DE ON DE.EntityId = T.DirectedEntityId
LEFT JOIN dbo.Drivers DR ON DR.DriverId = T.DriverId
LEFT JOIN dbo.Sectors S ON S.SectorId = T.SectorId
LEFT JOIN dbo.Vehicles V ON V.VehicleId = T.VehicleId
INNER JOIN dbo.Users CU ON CU.UserId = T.CreatedBy
LEFT JOIN dbo.Users MU ON MU.UserId = T.ModifiedBy
LEFT JOIN dbo.TransactionLines L ON L.TransId = T.TransId
GROUP BY T.TransId, T.TransNo, T.TransType, T.TransDate, T.FromStoreId, FSP.StorePath, T.ToStoreId, TSP.StorePath, T.OrderedBy, T.DirectorId, TD.DirectorName, T.DirectedEntityId, DE.EntityName, T.DriverId, DR.DriverName, T.SectorId, S.SectorName, T.VehicleId, V.UniqueNo, V.VehicleType, V.Model, V.Color, V.ManufactureYear, T.IsOilChange, T.CurrentMeter, T.NextMeter, T.Notes, T.IsCancelled, T.CreatedBy, CU.FullName, T.CreatedAt, T.ModifiedBy, MU.FullName, T.ModifiedAt;
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryCount', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_Report_TransactionsSummaryCount;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryCount
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');

 SELECT COUNT(1) AS TotalRows
 FROM dbo.vw_TransactionSummaryDetailed V
 WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
   AND (@TransType=N'ALL' OR V.TransType=@TransType)
   AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
   AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
   AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
   AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
   AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
   AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
   );
END
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_Report_TransactionsSummaryPaged;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @PageNumber INT=1,
    @PageSize INT=200,
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');
 IF @PageNumber<1 SET @PageNumber=1;
 IF @PageSize<1 SET @PageSize=200;
 IF @PageSize>1000 SET @PageSize=1000;
 DECLARE @Offset INT = (@PageNumber-1)*@PageSize;

 ;WITH SummaryData AS
 (
  SELECT V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
         ISNULL(V.FromStorePath,N'') AS FromStorePath,
         ISNULL(V.ToStorePath,N'') AS ToStorePath,
         V.DisplayDirectorName AS OrderedBy,
         V.DirectorName,
         V.DirectedEntityName,
         V.DriverName,
         V.SectorName,
         V.VehicleUniqueNo,
         V.VehicleType,
         V.Model,
         V.Color,
         V.ManufactureYear,
         V.CurrentMeter,
         V.NextMeter,
         CASE WHEN V.TransType=N'TRANSFER'
              THEN N'تحويل داخلي من: '+ISNULL(V.FromStorePath,N'')+N' إلى: '+ISNULL(V.ToStorePath,N'')
              ELSE V.Notes END AS Notes,
         V.IsCancelled,
         V.StatusText,
         ISNULL(STUFF((
             SELECT N'، ' + I2.ItemName
             FROM dbo.TransactionLines TL2
             INNER JOIN dbo.Items I2 ON I2.ItemId = TL2.ItemId
             WHERE TL2.TransId = V.TransId
             ORDER BY TL2.LineId
             FOR XML PATH(N''), TYPE
         ).value(N'.', N'NVARCHAR(MAX)'), 1, 2, N''), N'') AS ItemNames,
         COUNT(TL.LineId) AS LinesCount,
         CAST(ISNULL(SUM(TL.BaseQuantity),0) AS DECIMAL(18,3)) AS TotalBaseQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS InQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'OUT' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS OutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferInQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferOutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity WHEN V.TransType=N'OUT' THEN -TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS NetQuantity
  FROM dbo.vw_TransactionSummaryDetailed V
  LEFT JOIN dbo.TransactionLines TL ON TL.TransId=V.TransId
  WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
    AND (@TransType=N'ALL' OR V.TransType=@TransType)
    AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
    AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
    AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
    AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
    AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
    AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
    )
  GROUP BY V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
           V.FromStorePath, V.ToStorePath, V.DisplayDirectorName, V.DirectorName,
           V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo,
           V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter,
           V.NextMeter, V.Notes, V.IsCancelled, V.StatusText
 )
 SELECT * FROM SummaryData
 ORDER BY TransDate DESC, TransId DESC
 OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY;
END
GO

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
IF @AdminUserId IS NOT NULL
BEGIN
    INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminUserId, V.ScreenName, 1, 1, 1, 1, 1
    FROM (VALUES (N'Reports'),(N'TransactionLookups'),(N'TransactionDirectors'),(N'DirectedEntities'),(N'Drivers'),(N'Sectors'),(N'Vehicles')) V(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId=@AdminUserId AND P.ScreenName=V.ScreenName);

    UPDATE P
    SET CanView=1, CanAdd=1, CanEdit=1, CanDelete=1, CanPrint=1
    FROM dbo.UserPermissions P
    WHERE P.UserId=@AdminUserId
      AND P.ScreenName IN (N'Reports',N'TransactionLookups',N'TransactionDirectors',N'DirectedEntities',N'Drivers',N'Sectors',N'Vehicles');
END
GO
PRINT N'020_TransactionExtendedFields.sql completed successfully.';
GO


/* ===== END 020_TransactionExtendedFields.sql ===== */



/* ===== BEGIN 021_ReportsPermissionsAndFilters.sql ===== */

USE [LocalInventoryDB]
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryCount', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryCount;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryCount
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');

 SELECT COUNT(1) AS TotalRows
 FROM dbo.vw_TransactionSummaryDetailed V
 WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
   AND (@TransType=N'ALL' OR V.TransType=@TransType)
   AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
   AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
   AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
   AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
   AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
   AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
   );
END
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryPaged;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @PageNumber INT=1,
    @PageSize INT=200,
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');
 IF @PageNumber<1 SET @PageNumber=1;
 IF @PageSize<1 SET @PageSize=200;
 IF @PageSize>1000 SET @PageSize=1000;
 DECLARE @Offset INT = (@PageNumber-1)*@PageSize;

 ;WITH SummaryData AS
 (
  SELECT V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
         ISNULL(V.FromStorePath,N'') AS FromStorePath,
         ISNULL(V.ToStorePath,N'') AS ToStorePath,
         V.DisplayDirectorName AS OrderedBy,
         V.DirectorName,
         V.DirectedEntityName,
         V.DriverName,
         V.SectorName,
         V.VehicleUniqueNo,
         V.VehicleType,
         V.Model,
         V.Color,
         V.ManufactureYear,
         V.CurrentMeter,
         V.NextMeter,
         CASE WHEN V.TransType=N'TRANSFER'
              THEN N'تحويل داخلي من: '+ISNULL(V.FromStorePath,N'')+N' إلى: '+ISNULL(V.ToStorePath,N'')
              ELSE V.Notes END AS Notes,
         V.IsCancelled,
         V.StatusText,
         ISNULL(STUFF((
             SELECT N'، ' + I2.ItemName
             FROM dbo.TransactionLines TL2
             INNER JOIN dbo.Items I2 ON I2.ItemId = TL2.ItemId
             WHERE TL2.TransId = V.TransId
             ORDER BY TL2.LineId
             FOR XML PATH(N''), TYPE
         ).value(N'.', N'NVARCHAR(MAX)'), 1, 2, N''), N'') AS ItemNames,
         COUNT(TL.LineId) AS LinesCount,
         CAST(ISNULL(SUM(TL.BaseQuantity),0) AS DECIMAL(18,3)) AS TotalBaseQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS InQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'OUT' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS OutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferInQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferOutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity WHEN V.TransType=N'OUT' THEN -TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS NetQuantity
  FROM dbo.vw_TransactionSummaryDetailed V
  LEFT JOIN dbo.TransactionLines TL ON TL.TransId=V.TransId
  WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
    AND (@TransType=N'ALL' OR V.TransType=@TransType)
    AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
    AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
    AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
    AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
    AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
    AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
    )
  GROUP BY V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
           V.FromStorePath, V.ToStorePath, V.DisplayDirectorName, V.DirectorName,
           V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo,
           V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter,
           V.NextMeter, V.Notes, V.IsCancelled, V.StatusText
 )
 SELECT * FROM SummaryData
 ORDER BY TransDate DESC, TransId DESC
 OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY;
END
GO

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
IF @AdminUserId IS NOT NULL
BEGIN
    INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminUserId, V.ScreenName, 1, 1, 1, 1, 1
    FROM (VALUES (N'Reports'),(N'TransactionLookups'),(N'TransactionDirectors'),(N'DirectedEntities'),(N'Drivers'),(N'Sectors'),(N'Vehicles')) V(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId=@AdminUserId AND P.ScreenName=V.ScreenName);

    UPDATE P
    SET CanView=1, CanAdd=1, CanEdit=1, CanDelete=1, CanPrint=1
    FROM dbo.UserPermissions P
    WHERE P.UserId=@AdminUserId
      AND P.ScreenName IN (N'Reports',N'TransactionLookups',N'TransactionDirectors',N'DirectedEntities',N'Drivers',N'Sectors',N'Vehicles');
END
GO

PRINT N'021_ReportsPermissionsAndFilters.sql completed successfully.';
GO


/* ===== END 021_ReportsPermissionsAndFilters.sql ===== */



/* ===== BEGIN 022_OrganizedPermissions.sql ===== */

USE [LocalInventoryDB]
GO

/*
Phase 2 - Organized permissions for transaction definitions and reports.
Safe to run multiple times.
*/

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';

IF @AdminUserId IS NOT NULL
BEGIN
    MERGE dbo.UserPermissions AS T
    USING
    (
        SELECT @AdminUserId AS UserId, V.ScreenName
        FROM (VALUES
            (N'Dashboard'),
            (N'Transactions'),
            (N'TransactionLookups'),
            (N'TransactionDirectors'),
            (N'DirectedEntities'),
            (N'Drivers'),
            (N'Sectors'),
            (N'Vehicles'),
            (N'Reports'),
            (N'TransactionReportsAdvanced'),
            (N'Users')
        ) V(ScreenName)
    ) AS S
    ON T.UserId = S.UserId AND T.ScreenName = S.ScreenName
    WHEN MATCHED THEN
        UPDATE SET CanView = 1, CanAdd = 1, CanEdit = 1, CanDelete = 1, CanPrint = 1
    WHEN NOT MATCHED THEN
        INSERT (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
        VALUES (S.UserId, S.ScreenName, 1, 1, 1, 1, 1);
END
GO

/*
Optional backfill: if a non-admin user already had TransactionLookups full permission
before the granular split, give them view access only to the sub-tabs so their current
workflow is not suddenly blocked. Admin can later refine add/edit/delete/print.
*/
INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
SELECT P.UserId, V.ScreenName, 1, 0, 0, 0, 0
FROM dbo.UserPermissions P
CROSS JOIN (VALUES
    (N'TransactionDirectors'),
    (N'DirectedEntities'),
    (N'Drivers'),
    (N'Sectors'),
    (N'Vehicles')
) V(ScreenName)
WHERE P.ScreenName = N'TransactionLookups'
  AND P.CanView = 1
  AND NOT EXISTS
  (
      SELECT 1
      FROM dbo.UserPermissions X
      WHERE X.UserId = P.UserId
        AND X.ScreenName = V.ScreenName
  );
GO

/* Reports advanced permission: preserve users who can currently view Reports. */
INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
SELECT P.UserId, N'TransactionReportsAdvanced', P.CanView, 0, 0, 0, P.CanPrint
FROM dbo.UserPermissions P
WHERE P.ScreenName = N'Reports'
  AND NOT EXISTS
  (
      SELECT 1
      FROM dbo.UserPermissions X
      WHERE X.UserId = P.UserId
        AND X.ScreenName = N'TransactionReportsAdvanced'
  );
GO


/* ===== END 022_OrganizedPermissions.sql ===== */



/* ===== BEGIN 023_Phase3_Reports_Filters.sql ===== */

USE [LocalInventoryDB]
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryCount', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryCount;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryCount
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');

 SELECT COUNT(1) AS TotalRows
 FROM dbo.vw_TransactionSummaryDetailed V
 WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
   AND (@TransType=N'ALL' OR V.TransType=@TransType)
   AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
   AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
   AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
   AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
   AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
   AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
   );
END
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryPaged;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @PageNumber INT=1,
    @PageSize INT=200,
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');
 IF @PageNumber<1 SET @PageNumber=1;
 IF @PageSize<1 SET @PageSize=200;
 IF @PageSize>1000 SET @PageSize=1000;
 DECLARE @Offset INT = (@PageNumber-1)*@PageSize;

 ;WITH SummaryData AS
 (
  SELECT V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
         ISNULL(V.FromStorePath,N'') AS FromStorePath,
         ISNULL(V.ToStorePath,N'') AS ToStorePath,
         V.DisplayDirectorName AS OrderedBy,
         V.DirectorName,
         V.DirectedEntityName,
         V.DriverName,
         V.SectorName,
         V.VehicleUniqueNo,
         V.VehicleType,
         V.Model,
         V.Color,
         V.ManufactureYear,
         V.CurrentMeter,
         V.NextMeter,
         CASE WHEN V.TransType=N'TRANSFER'
              THEN N'تحويل داخلي من: '+ISNULL(V.FromStorePath,N'')+N' إلى: '+ISNULL(V.ToStorePath,N'')
              ELSE V.Notes END AS Notes,
         V.IsCancelled,
         V.StatusText,
         ISNULL(STUFF((
             SELECT N'، ' + I2.ItemName
             FROM dbo.TransactionLines TL2
             INNER JOIN dbo.Items I2 ON I2.ItemId = TL2.ItemId
             WHERE TL2.TransId = V.TransId
             ORDER BY TL2.LineId
             FOR XML PATH(N''), TYPE
         ).value(N'.', N'NVARCHAR(MAX)'), 1, 2, N''), N'') AS ItemNames,
         COUNT(TL.LineId) AS LinesCount,
         CAST(ISNULL(SUM(TL.BaseQuantity),0) AS DECIMAL(18,3)) AS TotalBaseQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS InQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'OUT' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS OutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferInQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferOutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity WHEN V.TransType=N'OUT' THEN -TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS NetQuantity
  FROM dbo.vw_TransactionSummaryDetailed V
  LEFT JOIN dbo.TransactionLines TL ON TL.TransId=V.TransId
  WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
    AND (@TransType=N'ALL' OR V.TransType=@TransType)
    AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
    AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
    AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
    AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
    AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
    AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
    )
  GROUP BY V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
           V.FromStorePath, V.ToStorePath, V.DisplayDirectorName, V.DirectorName,
           V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo,
           V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter,
           V.NextMeter, V.Notes, V.IsCancelled, V.StatusText
 )
 SELECT * FROM SummaryData
 ORDER BY TransDate DESC, TransId DESC
 OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY;
END
GO

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
IF @AdminUserId IS NOT NULL
BEGIN
    INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminUserId, V.ScreenName, 1, 1, 1, 1, 1
    FROM (VALUES (N'Reports'),(N'TransactionLookups'),(N'TransactionDirectors'),(N'DirectedEntities'),(N'Drivers'),(N'Sectors'),(N'Vehicles')) V(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId=@AdminUserId AND P.ScreenName=V.ScreenName);

    UPDATE P
    SET CanView=1, CanAdd=1, CanEdit=1, CanDelete=1, CanPrint=1
    FROM dbo.UserPermissions P
    WHERE P.UserId=@AdminUserId
      AND P.ScreenName IN (N'Reports',N'TransactionLookups',N'TransactionDirectors',N'DirectedEntities',N'Drivers',N'Sectors',N'Vehicles');
END
GO

PRINT N'021_ReportsPermissionsAndFilters.sql completed successfully.';
GO


/* ===== END 023_Phase3_Reports_Filters.sql ===== */



/* ===== BEGIN 024_UserReportColumnSettings.sql ===== */

USE [LocalInventoryDB]
GO

IF OBJECT_ID('dbo.UserReportColumnSettings', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.UserReportColumnSettings
    (
        SettingId INT IDENTITY(1,1) NOT NULL,
        UserId INT NOT NULL,
        ReportName NVARCHAR(100) NOT NULL,
        ColumnKey NVARCHAR(100) NOT NULL,
        IsVisible BIT NOT NULL CONSTRAINT DF_UserReportColumnSettings_IsVisible DEFAULT (1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_UserReportColumnSettings_CreatedAt DEFAULT (GETDATE()),
        UpdatedAt DATETIME NOT NULL CONSTRAINT DF_UserReportColumnSettings_UpdatedAt DEFAULT (GETDATE()),
        CONSTRAINT PK_UserReportColumnSettings PRIMARY KEY CLUSTERED (SettingId ASC),
        CONSTRAINT UQ_UserReportColumnSettings_User_Report_Column UNIQUE (UserId, ReportName, ColumnKey)
    );
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_UserReportColumnSettings_Users')
BEGIN
    ALTER TABLE dbo.UserReportColumnSettings
    ADD CONSTRAINT FK_UserReportColumnSettings_Users
    FOREIGN KEY (UserId) REFERENCES dbo.Users(UserId);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_UserReportColumnSettings_User_Report' AND object_id = OBJECT_ID('dbo.UserReportColumnSettings'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_UserReportColumnSettings_User_Report
    ON dbo.UserReportColumnSettings(UserId, ReportName)
    INCLUDE (ColumnKey, IsVisible);
END
GO

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';

IF @AdminUserId IS NOT NULL
BEGIN
    ;WITH Defaults AS
    (
        SELECT N'TransactionsSummary' AS ReportName, N'Stores' AS ColumnKey, CAST(1 AS BIT) AS IsVisible UNION ALL
        SELECT N'TransactionsSummary', N'Director', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Entity', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Driver', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Sector', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Vehicle', 1 UNION ALL
        SELECT N'TransactionsSummary', N'VehicleDetails', 0 UNION ALL
        SELECT N'TransactionsSummary', N'Meters', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Notes', 1 UNION ALL
        SELECT N'TransactionsSummary', N'Quantities', 1 UNION ALL
        SELECT N'TransactionsSummary', N'ItemNames', 1
    )
    INSERT INTO dbo.UserReportColumnSettings
    (
        UserId,
        ReportName,
        ColumnKey,
        IsVisible,
        CreatedAt,
        UpdatedAt
    )
    SELECT
        @AdminUserId,
        D.ReportName,
        D.ColumnKey,
        D.IsVisible,
        GETDATE(),
        GETDATE()
    FROM Defaults D
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.UserReportColumnSettings S
        WHERE S.UserId = @AdminUserId
          AND S.ReportName = D.ReportName
          AND S.ColumnKey = D.ColumnKey
    );
END
GO


/* ===== END 024_UserReportColumnSettings.sql ===== */



/* ===== BEGIN 025_Phase6_AuditLog.sql ===== */

USE [LocalInventoryDB]
GO

IF OBJECT_ID('dbo.AuditLog', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.AuditLog
    (
        AuditId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_AuditLog PRIMARY KEY,
        EntityName NVARCHAR(100) NOT NULL,
        EntityId INT NULL,
        ActionType NVARCHAR(50) NOT NULL,
        ActionDescription NVARCHAR(MAX) NULL,
        PerformedBy INT NULL,
        PerformedAt DATETIME NOT NULL CONSTRAINT DF_AuditLog_PerformedAt DEFAULT (GETDATE())
    );
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_AuditLog_Entity_PerformedAt' AND object_id = OBJECT_ID('dbo.AuditLog'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_AuditLog_Entity_PerformedAt
    ON dbo.AuditLog(EntityName, EntityId, PerformedAt DESC)
    INCLUDE(ActionType, PerformedBy);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_AuditLog_PerformedAt' AND object_id = OBJECT_ID('dbo.AuditLog'))
BEGIN
    CREATE NONCLUSTERED INDEX IX_AuditLog_PerformedAt
    ON dbo.AuditLog(PerformedAt DESC)
    INCLUDE(EntityName, EntityId, ActionType, PerformedBy);
END
GO

IF OBJECT_ID('dbo.usp_AuditLog_Write', 'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_AuditLog_Write;
GO

CREATE PROCEDURE dbo.usp_AuditLog_Write
    @EntityName NVARCHAR(100),
    @EntityId INT = NULL,
    @ActionType NVARCHAR(50),
    @ActionDescription NVARCHAR(MAX) = NULL,
    @PerformedBy INT = NULL
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.AuditLog
    (
        EntityName,
        EntityId,
        ActionType,
        ActionDescription,
        PerformedBy,
        PerformedAt
    )
    VALUES
    (
        @EntityName,
        @EntityId,
        @ActionType,
        @ActionDescription,
        @PerformedBy,
        GETDATE()
    );
END
GO

IF OBJECT_ID('dbo.vw_AuditLogDetailed', 'V') IS NOT NULL
    DROP VIEW dbo.vw_AuditLogDetailed;
GO

CREATE VIEW dbo.vw_AuditLogDetailed
AS
SELECT
    A.AuditId,
    A.EntityName,
    A.EntityId,
    A.ActionType,
    A.ActionDescription,
    A.PerformedBy,
    U.FullName AS PerformedByName,
    A.PerformedAt
FROM dbo.AuditLog A
LEFT JOIN dbo.Users U ON U.UserId = A.PerformedBy;
GO

IF COL_LENGTH('dbo.UserPermissions', 'ScreenName') IS NOT NULL
BEGIN
    DECLARE @AdminId INT;
    SELECT @AdminId = UserId FROM dbo.Users WHERE Username = N'admin';

    IF @AdminId IS NOT NULL
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM dbo.UserPermissions WHERE UserId = @AdminId AND ScreenName = N'AuditLog')
        BEGIN
            INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
            VALUES(@AdminId, N'AuditLog', 1, 1, 1, 1, 1);
        END
        ELSE
        BEGIN
            UPDATE dbo.UserPermissions
            SET CanView = 1, CanAdd = 1, CanEdit = 1, CanDelete = 1, CanPrint = 1
            WHERE UserId = @AdminId AND ScreenName = N'AuditLog';
        END
    END
END
GO


/* ===== END 025_Phase6_AuditLog.sql ===== */



/* ===== BEGIN 026_Phase7_Vehicle_Extended_Data.sql ===== */

USE [LocalInventoryDB]
GO

/* Phase 7: Vehicle / Asset extended master data. Safe and re-runnable. */
IF OBJECT_ID('dbo.Vehicles','U') IS NOT NULL
BEGIN
    IF COL_LENGTH('dbo.Vehicles','PlateNo') IS NULL
        ALTER TABLE dbo.Vehicles ADD PlateNo NVARCHAR(50) NULL;
    IF COL_LENGTH('dbo.Vehicles','VehicleNotes') IS NULL
        ALTER TABLE dbo.Vehicles ADD VehicleNotes NVARCHAR(500) NULL;
    IF COL_LENGTH('dbo.Vehicles','LastMeter') IS NULL
        ALTER TABLE dbo.Vehicles ADD LastMeter DECIMAL(18,2) NULL;
    IF COL_LENGTH('dbo.Vehicles','LastOilChangeDate') IS NULL
        ALTER TABLE dbo.Vehicles ADD LastOilChangeDate DATE NULL;
END
GO

IF OBJECT_ID(N'dbo.usp_QuickAddVehicle', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_QuickAddVehicle;
GO
CREATE PROCEDURE dbo.usp_QuickAddVehicle
    @UniqueNo NVARCHAR(100),
    @VehicleType NVARCHAR(150) = NULL,
    @Model NVARCHAR(150) = NULL,
    @Color NVARCHAR(100) = NULL,
    @ManufactureYear INT = NULL,
    @PlateNo NVARCHAR(50) = NULL,
    @VehicleNotes NVARCHAR(500) = NULL,
    @LastMeter DECIMAL(18,2) = NULL,
    @LastOilChangeDate DATE = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SET @UniqueNo = NULLIF(LTRIM(RTRIM(ISNULL(@UniqueNo,N''))),N'');
    IF @UniqueNo IS NULL
    BEGIN
        RAISERROR(N'الرقم المميز مطلوب.',16,1);
        RETURN;
    END;

    SET @VehicleType = NULLIF(LTRIM(RTRIM(ISNULL(@VehicleType,N''))),N'');
    SET @Model = NULLIF(LTRIM(RTRIM(ISNULL(@Model,N''))),N'');
    SET @Color = NULLIF(LTRIM(RTRIM(ISNULL(@Color,N''))),N'');
    SET @PlateNo = NULLIF(LTRIM(RTRIM(ISNULL(@PlateNo,N''))),N'');
    SET @VehicleNotes = NULLIF(LTRIM(RTRIM(ISNULL(@VehicleNotes,N''))),N'');

    DECLARE @Id INT;
    SELECT @Id = VehicleId FROM dbo.Vehicles WHERE UniqueNo = @UniqueNo;

    IF @Id IS NULL
    BEGIN
        INSERT INTO dbo.Vehicles
        (
            UniqueNo, VehicleType, Model, Color, ManufactureYear,
            PlateNo, VehicleNotes, LastMeter, LastOilChangeDate,
            IsActive
        )
        VALUES
        (
            @UniqueNo, @VehicleType, @Model, @Color, @ManufactureYear,
            @PlateNo, @VehicleNotes, @LastMeter, @LastOilChangeDate,
            1
        );
        SET @Id = SCOPE_IDENTITY();
    END
    ELSE
    BEGIN
        UPDATE dbo.Vehicles
        SET IsActive = 1,
            VehicleType = COALESCE(@VehicleType, VehicleType),
            Model = COALESCE(@Model, Model),
            Color = COALESCE(@Color, Color),
            ManufactureYear = COALESCE(@ManufactureYear, ManufactureYear),
            PlateNo = COALESCE(@PlateNo, PlateNo),
            VehicleNotes = COALESCE(@VehicleNotes, VehicleNotes),
            LastMeter = COALESCE(@LastMeter, LastMeter),
            LastOilChangeDate = COALESCE(@LastOilChangeDate, LastOilChangeDate)
        WHERE VehicleId = @Id;
    END;

    SELECT @Id AS VehicleId;
END
GO

/* Refresh detailed view when it exists so future reports can consume the new fields. */
IF OBJECT_ID('dbo.vw_TransactionSummaryDetailed','V') IS NOT NULL
BEGIN
    EXEC(N'
ALTER VIEW dbo.vw_TransactionSummaryDetailed
AS
SELECT
    T.TransId,
    T.TransNo,
    T.TransType,
    CASE T.TransType WHEN ''IN'' THEN N''قبض'' WHEN ''OUT'' THEN N''صرف'' WHEN ''TRANSFER'' THEN N''تحويل'' ELSE T.TransType END AS TransTypeName,
    T.TransDate,
    T.FromStoreId,
    FSP.StorePath AS FromStorePath,
    T.ToStoreId,
    TSP.StorePath AS ToStorePath,
    T.OrderedBy,
    T.DirectorId,
    TD.DirectorName,
    COALESCE(TD.DirectorName, NULLIF(T.OrderedBy,N'''')) AS DisplayDirectorName,
    T.DirectedEntityId,
    DE.EntityName AS DirectedEntityName,
    T.DriverId,
    DR.DriverName,
    T.SectorId,
    S.SectorName,
    T.VehicleId,
    V.UniqueNo AS VehicleUniqueNo,
    V.VehicleType,
    V.Model,
    V.Color,
    V.ManufactureYear,
    V.PlateNo,
    V.VehicleNotes,
    V.LastMeter,
    V.LastOilChangeDate,
    T.CurrentMeter,
    T.NextMeter,
    T.Notes,
    T.IsCancelled,
    CASE WHEN T.IsCancelled = 1 THEN N''ملغاة'' ELSE N''نشطة'' END AS StatusText,
    T.CancelledAt,
    T.CancelReason,
    T.CreatedBy,
    CU.FullName AS CreatedByName,
    T.CreatedAt,
    T.ModifiedBy,
    MU.FullName AS ModifiedByName,
    T.ModifiedAt,
    COUNT(L.LineId) AS LinesCount,
    ISNULL(SUM(L.Quantity), 0) AS TotalQuantity,
    ISNULL(SUM(L.BaseQuantity), 0) AS TotalBaseQuantity,
    (SELECT COUNT(1) FROM dbo.TransactionAttachments A WHERE A.TransId = T.TransId) AS AttachmentsCount
FROM dbo.Transactions T
LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
LEFT JOIN dbo.TransactionDirectors TD ON TD.DirectorId = T.DirectorId
LEFT JOIN dbo.DirectedEntities DE ON DE.EntityId = T.DirectedEntityId
LEFT JOIN dbo.Drivers DR ON DR.DriverId = T.DriverId
LEFT JOIN dbo.Sectors S ON S.SectorId = T.SectorId
LEFT JOIN dbo.Vehicles V ON V.VehicleId = T.VehicleId
INNER JOIN dbo.Users CU ON CU.UserId = T.CreatedBy
LEFT JOIN dbo.Users MU ON MU.UserId = T.ModifiedBy
LEFT JOIN dbo.TransactionLines L ON L.TransId = T.TransId
GROUP BY T.TransId, T.TransNo, T.TransType, T.TransDate, T.FromStoreId, FSP.StorePath, T.ToStoreId, TSP.StorePath,
    T.OrderedBy, T.DirectorId, TD.DirectorName, T.DirectedEntityId, DE.EntityName, T.DriverId, DR.DriverName,
    T.SectorId, S.SectorName, T.VehicleId, V.UniqueNo, V.VehicleType, V.Model, V.Color, V.ManufactureYear,
    V.PlateNo, V.VehicleNotes, V.LastMeter, V.LastOilChangeDate,
    T.IsOilChange, T.CurrentMeter, T.NextMeter, T.Notes, T.IsCancelled, T.CancelledAt, T.CancelReason,
    T.CreatedBy, CU.FullName, T.CreatedAt, T.ModifiedBy, MU.FullName, T.ModifiedAt;
');
END
GO

INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
SELECT U.UserId, N'Vehicles', 1, 1, 1, 1, 1
FROM dbo.Users U
WHERE U.Username = N'admin'
  AND NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId = U.UserId AND P.ScreenName = N'Vehicles');
GO


/* ===== END 026_Phase7_Vehicle_Extended_Data.sql ===== */



/* ===== BEGIN 027_Phase8_Oil_Change_Due_Report.sql ===== */


USE [LocalInventoryDB]
GO

/*
    Phase 8 - Oil Change Due Report and Alerts
    Safe, re-runnable upgrade script.
*/

IF OBJECT_ID('dbo.vw_VehicleOilDueStatus', 'V') IS NOT NULL
    DROP VIEW dbo.vw_VehicleOilDueStatus;
GO

CREATE VIEW dbo.vw_VehicleOilDueStatus
AS
WITH LastOilTransaction AS
(
    SELECT
        T.TransId,
        T.TransNo,
        T.TransDate,
        T.VehicleId,
        T.DriverId,
        T.SectorId,
        T.DirectorId,
        T.DirectedEntityId,
        T.CurrentMeter,
        T.NextMeter,
        T.Notes,
        ROW_NUMBER() OVER
        (
            PARTITION BY T.VehicleId
            ORDER BY T.TransDate DESC, T.TransId DESC
        ) AS RowNo
    FROM dbo.Transactions T
    WHERE T.IsCancelled = 0
      AND T.TransType = N'OUT'
      AND ISNULL(T.IsOilChange, 0) = 1
      AND T.VehicleId IS NOT NULL
      AND (T.CurrentMeter IS NOT NULL OR T.NextMeter IS NOT NULL)
)
SELECT
    V.VehicleId,
    V.UniqueNo AS VehicleUniqueNo,
    V.PlateNo,
    V.VehicleType,
    V.Model,
    V.Color,
    V.ManufactureYear,
    V.VehicleNotes,
    V.LastMeter AS VehicleLastMeter,
    V.LastOilChangeDate,
    L.TransId AS LastTransId,
    L.TransNo AS LastTransNo,
    L.TransDate AS LastTransDate,
    L.CurrentMeter AS LastTransactionMeter,
    L.NextMeter,
    CAST(COALESCE(V.LastMeter, L.CurrentMeter, 0) AS DECIMAL(18,2)) AS EffectiveCurrentMeter,
    CAST(CASE WHEN L.NextMeter IS NULL THEN NULL ELSE L.NextMeter - COALESCE(V.LastMeter, L.CurrentMeter, 0) END AS DECIMAL(18,2)) AS RemainingToNextOil,
    CASE
        WHEN L.NextMeter IS NULL THEN N'غير محدد'
        WHEN COALESCE(V.LastMeter, L.CurrentMeter, 0) >= L.NextMeter THEN N'مستحق الآن'
        WHEN L.NextMeter - COALESCE(V.LastMeter, L.CurrentMeter, 0) <= 500 THEN N'قريب الاستحقاق'
        ELSE N'غير مستحق'
    END AS OilDueStatus,
    CASE
        WHEN L.NextMeter IS NULL THEN 3
        WHEN COALESCE(V.LastMeter, L.CurrentMeter, 0) >= L.NextMeter THEN 0
        WHEN L.NextMeter - COALESCE(V.LastMeter, L.CurrentMeter, 0) <= 500 THEN 1
        ELSE 2
    END AS OilDueStatusCode,
    L.DriverId,
    D.DriverName,
    L.SectorId,
    S.SectorName,
    L.DirectorId,
    TD.DirectorName,
    L.DirectedEntityId,
    DE.EntityName AS DirectedEntityName,
    L.Notes AS LastTransactionNotes
FROM dbo.Vehicles V
LEFT JOIN LastOilTransaction L ON L.VehicleId = V.VehicleId AND L.RowNo = 1
LEFT JOIN dbo.Drivers D ON D.DriverId = L.DriverId
LEFT JOIN dbo.Sectors S ON S.SectorId = L.SectorId
LEFT JOIN dbo.TransactionDirectors TD ON TD.DirectorId = L.DirectorId
LEFT JOIN dbo.DirectedEntities DE ON DE.EntityId = L.DirectedEntityId
WHERE V.IsActive = 1
  AND L.TransId IS NOT NULL;
GO

IF OBJECT_ID('dbo.usp_Report_VehicleOilDue', 'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_VehicleOilDue;
GO

CREATE PROCEDURE dbo.usp_Report_VehicleOilDue
    @Status NVARCHAR(20) = N'ALL',
    @VehicleId INT = NULL,
    @SearchText NVARCHAR(300) = NULL,
    @RemainingThreshold DECIMAL(18,2) = 500
AS
BEGIN
    SET NOCOUNT ON;

    SET @Status = ISNULL(NULLIF(LTRIM(RTRIM(@Status)), N''), N'ALL');
    SET @SearchText = NULLIF(LTRIM(RTRIM(@SearchText)), N'');

    SELECT
        VehicleId,
        VehicleUniqueNo,
        PlateNo,
        VehicleType,
        Model,
        Color,
        ManufactureYear,
        VehicleLastMeter,
        LastOilChangeDate,
        LastTransNo,
        LastTransDate,
        LastTransactionMeter,
        NextMeter,
        EffectiveCurrentMeter,
        RemainingToNextOil,
        CASE
            WHEN NextMeter IS NULL THEN N'غير محدد'
            WHEN EffectiveCurrentMeter >= NextMeter THEN N'مستحق الآن'
            WHEN NextMeter - EffectiveCurrentMeter <= ISNULL(@RemainingThreshold, 500) THEN N'قريب الاستحقاق'
            ELSE N'غير مستحق'
        END AS OilDueStatus,
        CASE
            WHEN NextMeter IS NULL THEN 3
            WHEN EffectiveCurrentMeter >= NextMeter THEN 0
            WHEN NextMeter - EffectiveCurrentMeter <= ISNULL(@RemainingThreshold, 500) THEN 1
            ELSE 2
        END AS OilDueStatusCode,
        DriverName,
        SectorName,
        DirectorName,
        DirectedEntityName,
        VehicleNotes,
        LastTransactionNotes
    FROM dbo.vw_VehicleOilDueStatus
    WHERE (@VehicleId IS NULL OR @VehicleId <= 0 OR VehicleId = @VehicleId)
      AND
      (
          @Status = N'ALL'
          OR (@Status = N'DUE' AND NextMeter IS NOT NULL AND EffectiveCurrentMeter >= NextMeter)
          OR (@Status = N'SOON' AND NextMeter IS NOT NULL AND EffectiveCurrentMeter < NextMeter AND NextMeter - EffectiveCurrentMeter <= ISNULL(@RemainingThreshold, 500))
          OR (@Status = N'OK' AND NextMeter IS NOT NULL AND NextMeter - EffectiveCurrentMeter > ISNULL(@RemainingThreshold, 500))
          OR (@Status = N'UNKNOWN' AND NextMeter IS NULL)
      )
      AND
      (
          @SearchText IS NULL
          OR VehicleUniqueNo LIKE N'%' + @SearchText + N'%'
          OR ISNULL(PlateNo, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(VehicleType, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(Model, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(Color, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(DriverName, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(SectorName, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(DirectorName, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(DirectedEntityName, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(VehicleNotes, N'') LIKE N'%' + @SearchText + N'%'
          OR ISNULL(LastTransactionNotes, N'') LIKE N'%' + @SearchText + N'%'
      )
    ORDER BY
        CASE
            WHEN NextMeter IS NULL THEN 3
            WHEN EffectiveCurrentMeter >= NextMeter THEN 0
            WHEN NextMeter - EffectiveCurrentMeter <= ISNULL(@RemainingThreshold, 500) THEN 1
            ELSE 2
        END,
        RemainingToNextOil,
        VehicleUniqueNo;
END
GO

IF EXISTS (SELECT 1 FROM dbo.Users WHERE Username = N'admin')
BEGIN
    DECLARE @AdminId INT;
    SELECT @AdminId = UserId FROM dbo.Users WHERE Username = N'admin';

    IF NOT EXISTS (SELECT 1 FROM dbo.UserPermissions WHERE UserId = @AdminId AND ScreenName = N'OilChangeDueReport')
    BEGIN
        INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
        VALUES(@AdminId, N'OilChangeDueReport', 1, 0, 0, 0, 1);
    END
    ELSE
    BEGIN
        UPDATE dbo.UserPermissions
        SET CanView = 1, CanPrint = 1
        WHERE UserId = @AdminId AND ScreenName = N'OilChangeDueReport';
    END
END
GO


/* ===== END 027_Phase8_Oil_Change_Due_Report.sql ===== */

/* ===== BEGIN Advanced summary item/category/store filters ===== */
USE [LocalInventoryDB]
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryCount', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryCount;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryCount
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @FromStoreId INT=NULL,
    @ToStoreId INT=NULL,
    @CategoryId INT=NULL,
    @ItemId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');

 ;WITH CategoryScope AS
 (
    SELECT CategoryId
    FROM dbo.ItemCategories
    WHERE @CategoryId IS NOT NULL AND @CategoryId > 0 AND CategoryId = @CategoryId
    UNION ALL
    SELECT C.CategoryId
    FROM dbo.ItemCategories C
    INNER JOIN CategoryScope CS ON C.ParentCategoryId = CS.CategoryId
 )
 SELECT COUNT(DISTINCT V.TransId) AS TotalRows
 FROM dbo.vw_TransactionSummaryDetailed V
 LEFT JOIN dbo.TransactionLines TL ON TL.TransId = V.TransId
 LEFT JOIN dbo.Items I ON I.ItemId = TL.ItemId
 WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
   AND (@TransType=N'ALL' OR V.TransType=@TransType)
   AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
   AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
   AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
   AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
   AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
   AND (@FromStoreId IS NULL OR @FromStoreId<=0 OR V.FromStoreId=@FromStoreId)
   AND (@ToStoreId IS NULL OR @ToStoreId<=0 OR V.ToStoreId=@ToStoreId)
   AND (@ItemId IS NULL OR @ItemId<=0 OR TL.ItemId=@ItemId)
   AND (@CategoryId IS NULL OR @CategoryId<=0 OR I.CategoryId IN (SELECT CategoryId FROM CategoryScope))
   AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(I.ItemName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(I.ItemCode,N'') LIKE N'%' + @SearchText + N'%'
   )
 OPTION (MAXRECURSION 32767);
END
GO

IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NOT NULL
    DROP PROCEDURE dbo.usp_Report_TransactionsSummaryPaged;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom DATE,
    @DateTo DATE,
    @TransType NVARCHAR(10)=N'ALL',
    @PageNumber INT=1,
    @PageSize INT=200,
    @DirectorId INT=NULL,
    @DirectedEntityId INT=NULL,
    @DriverId INT=NULL,
    @SectorId INT=NULL,
    @VehicleId INT=NULL,
    @FromStoreId INT=NULL,
    @ToStoreId INT=NULL,
    @CategoryId INT=NULL,
    @ItemId INT=NULL,
    @SearchText NVARCHAR(300)=NULL
)
AS
BEGIN
 SET NOCOUNT ON;
 SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SET @SearchText=NULLIF(LTRIM(RTRIM(ISNULL(@SearchText,N''))),N'');
 IF @PageNumber<1 SET @PageNumber=1;
 IF @PageSize<1 SET @PageSize=200;
 IF @PageSize>1000 SET @PageSize=1000;
 DECLARE @Offset INT = (@PageNumber-1)*@PageSize;

 ;WITH CategoryScope AS
 (
    SELECT CategoryId
    FROM dbo.ItemCategories
    WHERE @CategoryId IS NOT NULL AND @CategoryId > 0 AND CategoryId = @CategoryId
    UNION ALL
    SELECT C.CategoryId
    FROM dbo.ItemCategories C
    INNER JOIN CategoryScope CS ON C.ParentCategoryId = CS.CategoryId
 ),
 SummaryData AS
 (
  SELECT V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
         ISNULL(V.FromStorePath,N'') AS FromStorePath,
         ISNULL(V.ToStorePath,N'') AS ToStorePath,
         V.DisplayDirectorName AS OrderedBy,
         V.DirectorName,
         V.DirectedEntityName,
         V.DriverName,
         V.SectorName,
         V.VehicleUniqueNo,
         V.VehicleType,
         V.Model,
         V.Color,
         V.ManufactureYear,
         V.CurrentMeter,
         V.NextMeter,
         CASE WHEN V.TransType=N'TRANSFER'
              THEN N'تحويل داخلي من: '+ISNULL(V.FromStorePath,N'')+N' إلى: '+ISNULL(V.ToStorePath,N'')
              ELSE V.Notes END AS Notes,
         V.IsCancelled,
         V.StatusText,
         ISNULL(STUFF((
             SELECT N'، ' + I2.ItemName
             FROM dbo.TransactionLines TL2
             INNER JOIN dbo.Items I2 ON I2.ItemId = TL2.ItemId
             WHERE TL2.TransId = V.TransId
             ORDER BY TL2.LineId
             FOR XML PATH(N''), TYPE
         ).value(N'.', N'NVARCHAR(MAX)'), 1, 2, N''), N'') AS ItemNames,
         COUNT(TL.LineId) AS LinesCount,
         CAST(ISNULL(SUM(TL.BaseQuantity),0) AS DECIMAL(18,3)) AS TotalBaseQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS InQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'OUT' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS OutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferInQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'TRANSFER' THEN TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS TransferOutQuantity,
         CAST(ISNULL(SUM(CASE WHEN V.TransType=N'IN' THEN TL.BaseQuantity WHEN V.TransType=N'OUT' THEN -TL.BaseQuantity ELSE 0 END),0) AS DECIMAL(18,3)) AS NetQuantity
  FROM dbo.vw_TransactionSummaryDetailed V
  LEFT JOIN dbo.TransactionLines TL ON TL.TransId=V.TransId
  LEFT JOIN dbo.Items I ON I.ItemId=TL.ItemId
  WHERE V.TransDate>=@DateFrom AND V.TransDate<=@DateTo
    AND (@TransType=N'ALL' OR V.TransType=@TransType)
    AND (@DirectorId IS NULL OR @DirectorId<=0 OR V.DirectorId=@DirectorId)
    AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR V.DirectedEntityId=@DirectedEntityId)
    AND (@DriverId IS NULL OR @DriverId<=0 OR V.DriverId=@DriverId)
    AND (@SectorId IS NULL OR @SectorId<=0 OR V.SectorId=@SectorId)
    AND (@VehicleId IS NULL OR @VehicleId<=0 OR V.VehicleId=@VehicleId)
    AND (@FromStoreId IS NULL OR @FromStoreId<=0 OR V.FromStoreId=@FromStoreId)
    AND (@ToStoreId IS NULL OR @ToStoreId<=0 OR V.ToStoreId=@ToStoreId)
    AND (@ItemId IS NULL OR @ItemId<=0 OR TL.ItemId=@ItemId)
    AND (@CategoryId IS NULL OR @CategoryId<=0 OR I.CategoryId IN (SELECT CategoryId FROM CategoryScope))
    AND (
        @SearchText IS NULL
        OR V.TransNo LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DisplayDirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DirectedEntityName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.DriverName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.SectorName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.VehicleUniqueNo,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(V.Notes,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(I.ItemName,N'') LIKE N'%' + @SearchText + N'%'
        OR ISNULL(I.ItemCode,N'') LIKE N'%' + @SearchText + N'%'
    )
  GROUP BY V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate,
           V.FromStorePath, V.ToStorePath, V.DisplayDirectorName, V.DirectorName,
           V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo,
           V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter,
           V.NextMeter, V.Notes, V.IsCancelled, V.StatusText
 )
 SELECT * FROM SummaryData
 ORDER BY TransDate DESC, TransId DESC
 OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY
 OPTION (MAXRECURSION 32767);
END
GO

PRINT N'Advanced summary item/category/store filters installed.';
GO
/* ===== END Advanced summary item/category/store filters ===== */


/* =============================================================
   Remove obsolete AssetType column from Vehicles after all dependent
   procedures and views have been recreated without referencing it.
   ============================================================= */
IF COL_LENGTH(N'dbo.Vehicles', N'AssetType') IS NOT NULL
BEGIN
    ALTER TABLE dbo.Vehicles DROP COLUMN AssetType;
END
GO

/* =============================================================
   Oil due snapshot final fix
   Keeps Vehicles.LastMeter and Vehicles.LastOilChangeDate derived
   from the latest non-cancelled OUT transaction that has meter data.
   AssetType has been removed from the UI, procedures, views, and database schema.
   ============================================================= */
IF OBJECT_ID(N'dbo.trg_Transactions_UpdateVehicleOilSnapshot', N'TR') IS NOT NULL
    DROP TRIGGER dbo.trg_Transactions_UpdateVehicleOilSnapshot;
GO
CREATE TRIGGER dbo.trg_Transactions_UpdateVehicleOilSnapshot
ON dbo.Transactions
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;

    ;WITH AffectedVehicles AS
    (
        SELECT DISTINCT VehicleId FROM inserted WHERE VehicleId IS NOT NULL
        UNION
        SELECT DISTINCT VehicleId FROM deleted WHERE VehicleId IS NOT NULL
    ),
    LatestOil AS
    (
        SELECT
            A.VehicleId,
            X.CurrentMeter,
            X.TransDate
        FROM AffectedVehicles A
        OUTER APPLY
        (
            SELECT TOP 1
                T.CurrentMeter,
                T.TransDate
            FROM dbo.Transactions T
            WHERE T.VehicleId = A.VehicleId
              AND T.IsCancelled = 0
              AND T.TransType = N'OUT'
              AND (T.CurrentMeter IS NOT NULL OR T.NextMeter IS NOT NULL)
            ORDER BY T.TransDate DESC, T.TransId DESC
        ) X
    )
    UPDATE V
    SET
        V.LastMeter = CASE WHEN L.CurrentMeter IS NOT NULL THEN L.CurrentMeter ELSE V.LastMeter END,
        V.LastOilChangeDate = CASE WHEN L.TransDate IS NOT NULL THEN CAST(L.TransDate AS DATE) ELSE V.LastOilChangeDate END
    FROM dbo.Vehicles V
    INNER JOIN LatestOil L ON L.VehicleId = V.VehicleId;
END;
GO

;WITH LatestOil AS
(
    SELECT
        T.VehicleId,
        T.CurrentMeter,
        T.TransDate,
        ROW_NUMBER() OVER(PARTITION BY T.VehicleId ORDER BY T.TransDate DESC, T.TransId DESC) AS RowNo
    FROM dbo.Transactions T
    WHERE T.VehicleId IS NOT NULL
      AND T.IsCancelled = 0
      AND T.TransType = N'OUT'
      AND ISNULL(T.IsOilChange, 0) = 1
      AND (T.CurrentMeter IS NOT NULL OR T.NextMeter IS NOT NULL)
)
UPDATE V
SET
    V.LastMeter = COALESCE(L.CurrentMeter, V.LastMeter),
    V.LastOilChangeDate = CAST(L.TransDate AS DATE)
FROM dbo.Vehicles V
INNER JOIN LatestOil L ON L.VehicleId = V.VehicleId AND L.RowNo = 1;
GO


/* User-specific report font size settings */
IF OBJECT_ID(N'dbo.UserReportDisplaySettings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.UserReportDisplaySettings
    (
        UserId INT NOT NULL,
        ReportName NVARCHAR(100) NOT NULL,
        FontSize DECIMAL(4,1) NOT NULL CONSTRAINT DF_UserReportDisplaySettings_FontSize DEFAULT (9.0),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_UserReportDisplaySettings_CreatedAt DEFAULT (GETDATE()),
        UpdatedAt DATETIME NOT NULL CONSTRAINT DF_UserReportDisplaySettings_UpdatedAt DEFAULT (GETDATE()),
        CONSTRAINT PK_UserReportDisplaySettings PRIMARY KEY (UserId, ReportName),
        CONSTRAINT FK_UserReportDisplaySettings_Users FOREIGN KEY (UserId) REFERENCES dbo.Users(UserId),
        CONSTRAINT CK_UserReportDisplaySettings_FontSize CHECK (FontSize BETWEEN 7.0 AND 20.0)
    );
END;
GO

/* Upgrade: Dynamic report footer signatories */
IF OBJECT_ID(N'dbo.ReportFooterSignatories', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ReportFooterSignatories
    (
        SignatoryId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_ReportFooterSignatories PRIMARY KEY,
        Title NVARCHAR(100) NOT NULL,
        PersonName NVARCHAR(200) NULL,
        DisplayOrder INT NOT NULL CONSTRAINT DF_ReportFooterSignatories_DisplayOrder DEFAULT(1),
        IsActive BIT NOT NULL CONSTRAINT DF_ReportFooterSignatories_IsActive DEFAULT(1),
        CreatedAt DATETIME NOT NULL CONSTRAINT DF_ReportFooterSignatories_CreatedAt DEFAULT(GETDATE())
    );
END
GO
IF OBJECT_ID(N'dbo.usp_GetReportFooterSignatories', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_GetReportFooterSignatories;
GO
CREATE PROCEDURE dbo.usp_GetReportFooterSignatories AS
BEGIN
 SET NOCOUNT ON;
 SELECT SignatoryId, Title, PersonName, DisplayOrder, IsActive FROM dbo.ReportFooterSignatories WHERE IsActive=1 ORDER BY DisplayOrder, SignatoryId;
END
GO
IF OBJECT_ID(N'dbo.usp_ClearReportFooterSignatories', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_ClearReportFooterSignatories;
GO
CREATE PROCEDURE dbo.usp_ClearReportFooterSignatories AS BEGIN SET NOCOUNT ON; DELETE FROM dbo.ReportFooterSignatories; END
GO
IF OBJECT_ID(N'dbo.usp_AddReportFooterSignatory', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_AddReportFooterSignatory;
GO
CREATE PROCEDURE dbo.usp_AddReportFooterSignatory @Title NVARCHAR(100), @PersonName NVARCHAR(200)=NULL, @DisplayOrder INT AS
BEGIN
 SET NOCOUNT ON;
 INSERT INTO dbo.ReportFooterSignatories(Title,PersonName,DisplayOrder,IsActive)
 VALUES(NULLIF(LTRIM(RTRIM(@Title)),N''),NULLIF(LTRIM(RTRIM(ISNULL(@PersonName,N''))),N''),@DisplayOrder,1);
END
GO
