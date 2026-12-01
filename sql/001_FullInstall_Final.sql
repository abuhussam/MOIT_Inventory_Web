/* ============================================================
   001_FullInstall_Final.sql
   LocalInventorySystem - final embedded database script
   Purpose: Fresh install only. Creates LocalInventoryDB from scratch.
   Notes:
   - Uses default SQL Server data/log locations (no hard-coded MDF path).
   - Includes all Phase 1-9 database changes and admin user.
   ============================================================ */

USE [master]
GO
IF DB_ID(N'LocalInventoryDB') IS NULL
BEGIN
    CREATE DATABASE [LocalInventoryDB];
END
GO
ALTER DATABASE [LocalInventoryDB] SET COMPATIBILITY_LEVEL = 120
GO
IF (1 = FULLTEXTSERVICEPROPERTY('IsFullTextInstalled'))
begin
EXEC [LocalInventoryDB].[dbo].[sp_fulltext_database] @action = 'enable'
end
GO
ALTER DATABASE [LocalInventoryDB] SET ANSI_NULL_DEFAULT OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET ANSI_NULLS OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET ANSI_PADDING OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET ANSI_WARNINGS OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET ARITHABORT OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET AUTO_CLOSE ON 
GO
ALTER DATABASE [LocalInventoryDB] SET AUTO_SHRINK OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET AUTO_UPDATE_STATISTICS ON 
GO
ALTER DATABASE [LocalInventoryDB] SET CURSOR_CLOSE_ON_COMMIT OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET CURSOR_DEFAULT  GLOBAL 
GO
ALTER DATABASE [LocalInventoryDB] SET CONCAT_NULL_YIELDS_NULL OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET NUMERIC_ROUNDABORT OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET QUOTED_IDENTIFIER OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET RECURSIVE_TRIGGERS OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET  ENABLE_BROKER 
GO
ALTER DATABASE [LocalInventoryDB] SET AUTO_UPDATE_STATISTICS_ASYNC OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET DATE_CORRELATION_OPTIMIZATION OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET TRUSTWORTHY OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET ALLOW_SNAPSHOT_ISOLATION OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET PARAMETERIZATION SIMPLE 
GO
ALTER DATABASE [LocalInventoryDB] SET READ_COMMITTED_SNAPSHOT OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET HONOR_BROKER_PRIORITY OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET RECOVERY SIMPLE 
GO
ALTER DATABASE [LocalInventoryDB] SET  MULTI_USER 
GO
ALTER DATABASE [LocalInventoryDB] SET PAGE_VERIFY CHECKSUM  
GO
ALTER DATABASE [LocalInventoryDB] SET DB_CHAINING OFF 
GO
ALTER DATABASE [LocalInventoryDB] SET FILESTREAM( NON_TRANSACTED_ACCESS = OFF ) 
GO
ALTER DATABASE [LocalInventoryDB] SET TARGET_RECOVERY_TIME = 0 SECONDS 
GO
ALTER DATABASE [LocalInventoryDB] SET DELAYED_DURABILITY = DISABLED 
GO
USE [LocalInventoryDB]
GO
/****** Object:  UserDefinedTableType [dbo].[TransactionAttachmentTVP]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE TYPE [dbo].[TransactionAttachmentTVP] AS TABLE(
	[FileName] [nvarchar](260) NOT NULL,
	[FileExtension] [nvarchar](20) NOT NULL,
	[FileData] [varbinary](max) NOT NULL
)
GO
/****** Object:  UserDefinedTableType [dbo].[TransactionLineTVP]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE TYPE [dbo].[TransactionLineTVP] AS TABLE(
	[ItemId] [int] NOT NULL,
	[UnitId] [int] NOT NULL,
	[Quantity] [decimal](18, 3) NOT NULL
)
GO
/****** Object:  Table [dbo].[AnnualInventoryAudit]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[AnnualInventoryAudit](
	[AuditId] [int] IDENTITY(1,1) NOT NULL,
	[InventoryId] [int] NOT NULL,
	[ActionType] [nvarchar](50) NOT NULL,
	[ActionDescription] [nvarchar](1000) NOT NULL,
	[PerformedBy] [int] NOT NULL,
	[PerformedAt] [datetime] NOT NULL CONSTRAINT [DF_AnnualInventoryAudit_PerformedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_AnnualInventoryAudit] PRIMARY KEY CLUSTERED 
(
	[AuditId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[AnnualInventoryLines]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[AnnualInventoryLines](
	[InventoryLineId] [int] IDENTITY(1,1) NOT NULL,
	[InventoryId] [int] NOT NULL,
	[ItemId] [int] NOT NULL,
	[UnitId] [int] NOT NULL,
	[SystemQuantity] [decimal](18, 3) NOT NULL CONSTRAINT [DF_AnnualInventoryLines_SystemQuantity]  DEFAULT ((0)),
	[CountedQuantity] [decimal](18, 3) NULL,
	[DifferenceQuantity] [decimal](18, 3) NULL,
	[ApprovalSystemQuantity] [decimal](18, 3) NULL,
	[AdjustmentQuantity] [decimal](18, 3) NULL,
	[LineStatus] [nvarchar](20) NOT NULL CONSTRAINT [DF_AnnualInventoryLines_LineStatus]  DEFAULT (N'NOT_COUNTED'),
	[Notes] [nvarchar](500) NULL,
	[CountedBy] [int] NULL,
	[CountedAt] [datetime] NULL,
	[UpdatedBy] [int] NULL,
	[UpdatedAt] [datetime] NULL,
 CONSTRAINT [PK_AnnualInventoryLines] PRIMARY KEY CLUSTERED 
(
	[InventoryLineId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_AnnualInventoryLines_Inventory_Item] UNIQUE NONCLUSTERED 
(
	[InventoryId] ASC,
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[AnnualInventorySessions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[AnnualInventorySessions](
	[InventoryId] [int] IDENTITY(1,1) NOT NULL,
	[InventoryNo] [nvarchar](50) NOT NULL,
	[InventoryYear] [int] NOT NULL,
	[StoreId] [int] NOT NULL,
	[InventoryDate] [date] NOT NULL,
	[Status] [nvarchar](20) NOT NULL CONSTRAINT [DF_AnnualInventorySessions_Status]  DEFAULT (N'DRAFT'),
	[Notes] [nvarchar](max) NULL,
	[CreatedBy] [int] NOT NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_AnnualInventorySessions_CreatedAt]  DEFAULT (getdate()),
	[StartedBy] [int] NULL,
	[StartedAt] [datetime] NULL,
	[ReviewedBy] [int] NULL,
	[ReviewedAt] [datetime] NULL,
	[ApprovedBy] [int] NULL,
	[ApprovedAt] [datetime] NULL,
	[ClosedBy] [int] NULL,
	[ClosedAt] [datetime] NULL,
	[CancelledBy] [int] NULL,
	[CancelledAt] [datetime] NULL,
	[CancelReason] [nvarchar](500) NULL,
	[AdjustmentInTransId] [int] NULL,
	[AdjustmentOutTransId] [int] NULL,
 CONSTRAINT [PK_AnnualInventorySessions] PRIMARY KEY CLUSTERED 
(
	[InventoryId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_AnnualInventorySessions_InventoryNo] UNIQUE NONCLUSTERED 
(
	[InventoryNo] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveDocumentAudit]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveDocumentAudit](
	[ArchiveAuditId] [int] IDENTITY(1,1) NOT NULL,
	[DocumentId] [int] NOT NULL,
	[ActionType] [nvarchar](50) NOT NULL,
	[ActionDescription] [nvarchar](1000) NOT NULL,
	[PerformedBy] [int] NOT NULL,
	[PerformedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveDocumentAudit_PerformedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ArchiveDocumentAudit] PRIMARY KEY CLUSTERED 
(
	[ArchiveAuditId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveDocumentFiles]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
SET ANSI_PADDING ON
GO
CREATE TABLE [dbo].[ArchiveDocumentFiles](
	[FileId] [int] IDENTITY(1,1) NOT NULL,
	[DocumentId] [int] NOT NULL,
	[FileName] [nvarchar](260) NOT NULL,
	[FileExtension] [nvarchar](20) NOT NULL,
	[FileData] [varbinary](max) NOT NULL,
	[FileSizeBytes] [bigint] NULL,
	[IsPrimary] [bit] NOT NULL CONSTRAINT [DF_ArchiveDocumentFiles_IsPrimary]  DEFAULT ((1)),
	[UploadedBy] [int] NOT NULL,
	[UploadedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveDocumentFiles_UploadedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ArchiveDocumentFiles] PRIMARY KEY CLUSTERED 
(
	[FileId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
SET ANSI_PADDING OFF
GO
/****** Object:  Table [dbo].[ArchiveDocumentPermissions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveDocumentPermissions](
	[PermissionId] [int] IDENTITY(1,1) NOT NULL,
	[DocumentId] [int] NOT NULL,
	[UserId] [int] NOT NULL,
	[CanView] [bit] NOT NULL,
	[CanEdit] [bit] NOT NULL,
	[CanDelete] [bit] NOT NULL,
	[GrantedBy] [int] NULL,
	[GrantedAt] [datetime] NOT NULL,
 CONSTRAINT [PK_ArchiveDocumentPermissions] PRIMARY KEY CLUSTERED 
(
	[PermissionId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchiveDocumentPermissions_Document_User] UNIQUE NONCLUSTERED 
(
	[DocumentId] ASC,
	[UserId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveDocuments]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveDocuments](
	[DocumentId] [int] IDENTITY(1,1) NOT NULL,
	[DocumentNo] [nvarchar](50) NOT NULL,
	[DocumentType] [nvarchar](100) NOT NULL,
	[DocumentDirection] [tinyint] NOT NULL CONSTRAINT [DF_ArchiveDocuments_Direction]  DEFAULT ((0)),
	[ConfidentialityLevel] [tinyint] NOT NULL CONSTRAINT [DF_ArchiveDocuments_Confidentiality]  DEFAULT ((0)),
	[ReferenceNo] [nvarchar](100) NULL,
	[DocumentDate] [date] NOT NULL,
	[EntityName] [nvarchar](200) NULL,
	[Title] [nvarchar](300) NOT NULL,
	[Notes] [nvarchar](1000) NULL,
	[OwnerUserId] [int] NOT NULL,
	[CreatedBy] [int] NOT NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveDocuments_CreatedAt]  DEFAULT (getdate()),
	[UpdatedBy] [int] NULL,
	[UpdatedAt] [datetime] NULL,
	[IsDeleted] [bit] NOT NULL CONSTRAINT [DF_ArchiveDocuments_IsDeleted]  DEFAULT ((0)),
	[DeletedBy] [int] NULL,
	[DeletedAt] [datetime] NULL,
	[FolderId] [int] NULL,
	[DocumentPasswordHash] [nvarchar](256) NULL,
	[DocumentPasswordSalt] [nvarchar](100) NULL,
 CONSTRAINT [PK_ArchiveDocuments] PRIMARY KEY CLUSTERED 
(
	[DocumentId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchiveDocuments_DocumentNo] UNIQUE NONCLUSTERED 
(
	[DocumentNo] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveFolderPermissions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveFolderPermissions](
	[FolderPermissionId] [int] IDENTITY(1,1) NOT NULL,
	[FolderId] [int] NOT NULL,
	[UserId] [int] NOT NULL,
	[CanView] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_CanView]  DEFAULT ((1)),
	[CanAdd] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_CanAdd]  DEFAULT ((0)),
	[CanEdit] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_CanEdit]  DEFAULT ((0)),
	[CanDelete] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_CanDelete]  DEFAULT ((0)),
	[CanGrant] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_CanGrant]  DEFAULT ((0)),
	[GrantedBy] [int] NULL,
	[GrantedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveFolderPermissions_GrantedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ArchiveFolderPermissions] PRIMARY KEY CLUSTERED 
(
	[FolderPermissionId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchiveFolderPermissions_Folder_User] UNIQUE NONCLUSTERED 
(
	[FolderId] ASC,
	[UserId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveFolderPermissionsAdvanced]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveFolderPermissionsAdvanced](
	[FolderPermissionId] [int] IDENTITY(1,1) NOT NULL,
	[FolderId] [int] NOT NULL,
	[PrincipalType] [nvarchar](20) NOT NULL,
	[PrincipalId] [int] NOT NULL,
	[PermissionMode] [nvarchar](20) NOT NULL CONSTRAINT [DF_ArchiveFolderPermissionsAdvanced_Mode]  DEFAULT (N'ALLOW'),
	[CanViewFolder] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanViewFolder]  DEFAULT ((1)),
	[CanViewDocuments] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanViewDocuments]  DEFAULT ((1)),
	[CanOpenFiles] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanOpenFiles]  DEFAULT ((1)),
	[CanAddDocuments] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanAddDocuments]  DEFAULT ((0)),
	[CanEditDocuments] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanEditDocuments]  DEFAULT ((0)),
	[CanDeleteDocuments] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanDeleteDocuments]  DEFAULT ((0)),
	[CanPrintDocuments] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanPrintDocuments]  DEFAULT ((0)),
	[CanGrantPermission] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanGrantPermission]  DEFAULT ((0)),
	[ApplyToChildren] [bit] NOT NULL CONSTRAINT [DF_AFPA_ApplyToChildren]  DEFAULT ((1)),
	[TemplateId] [int] NULL,
	[Notes] [nvarchar](500) NULL,
	[CreatedBy] [int] NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_AFPA_CreatedAt]  DEFAULT (getdate()),
	[UpdatedBy] [int] NULL,
	[UpdatedAt] [datetime] NULL,
	[CanCreateSubFolders] [bit] NOT NULL CONSTRAINT [DF_AFPA_CanCreateSubFolders]  DEFAULT ((0)),
 CONSTRAINT [PK_ArchiveFolderPermissionsAdvanced] PRIMARY KEY CLUSTERED 
(
	[FolderPermissionId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_AFPA] UNIQUE NONCLUSTERED 
(
	[FolderId] ASC,
	[PrincipalType] ASC,
	[PrincipalId] ASC,
	[PermissionMode] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveFolders]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveFolders](
	[FolderId] [int] IDENTITY(1,1) NOT NULL,
	[ParentFolderId] [int] NULL,
	[FolderName] [nvarchar](200) NOT NULL,
	[FolderPath] [nvarchar](1000) NULL,
	[ConfidentialityLevel] [tinyint] NOT NULL CONSTRAINT [DF_ArchiveFolders_Confidentiality]  DEFAULT ((0)),
	[PasswordHash] [nvarchar](256) NULL,
	[PasswordSalt] [nvarchar](100) NULL,
	[CreatedBy] [int] NOT NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveFolders_CreatedAt]  DEFAULT (getdate()),
	[UpdatedBy] [int] NULL,
	[UpdatedAt] [datetime] NULL,
	[IsDeleted] [bit] NOT NULL CONSTRAINT [DF_ArchiveFolders_IsDeleted]  DEFAULT ((0)),
	[DeletedBy] [int] NULL,
	[DeletedAt] [datetime] NULL,
 CONSTRAINT [PK_ArchiveFolders] PRIMARY KEY CLUSTERED 
(
	[FolderId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveNumberCounters]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveNumberCounters](
	[DocumentYear] [int] NOT NULL,
	[LastNumber] [int] NOT NULL CONSTRAINT [DF_ArchiveNumberCounters_LastNumber]  DEFAULT ((0)),
 CONSTRAINT [PK_ArchiveNumberCounters] PRIMARY KEY CLUSTERED 
(
	[DocumentYear] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchivePermissionTemplates]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchivePermissionTemplates](
	[TemplateId] [int] IDENTITY(1,1) NOT NULL,
	[TemplateName] [nvarchar](150) NOT NULL,
	[Description] [nvarchar](500) NULL,
	[CanViewFolder] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanViewFolder]  DEFAULT ((1)),
	[CanViewDocuments] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanViewDocuments]  DEFAULT ((1)),
	[CanOpenFiles] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanOpenFiles]  DEFAULT ((1)),
	[CanAddDocuments] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanAddDocuments]  DEFAULT ((0)),
	[CanEditDocuments] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanEditDocuments]  DEFAULT ((0)),
	[CanDeleteDocuments] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanDeleteDocuments]  DEFAULT ((0)),
	[CanPrintDocuments] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanPrintDocuments]  DEFAULT ((0)),
	[CanGrantPermission] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanGrantPermission]  DEFAULT ((0)),
	[IsSystem] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_IsSystem]  DEFAULT ((0)),
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_IsActive]  DEFAULT ((1)),
	[CreatedBy] [int] NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CreatedAt]  DEFAULT (getdate()),
	[CanCreateSubFolders] [bit] NOT NULL CONSTRAINT [DF_ArchiveTemplates_CanCreateSubFolders]  DEFAULT ((0)),
 CONSTRAINT [PK_ArchivePermissionTemplates] PRIMARY KEY CLUSTERED 
(
	[TemplateId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchivePermissionTemplates_TemplateName] UNIQUE NONCLUSTERED 
(
	[TemplateName] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveSecurityGroups]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveSecurityGroups](
	[GroupId] [int] IDENTITY(1,1) NOT NULL,
	[GroupName] [nvarchar](150) NOT NULL,
	[Description] [nvarchar](500) NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_ArchiveSecurityGroups_IsActive]  DEFAULT ((1)),
	[CreatedBy] [int] NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveSecurityGroups_CreatedAt]  DEFAULT (getdate()),
	[UpdatedBy] [int] NULL,
	[UpdatedAt] [datetime] NULL,
 CONSTRAINT [PK_ArchiveSecurityGroups] PRIMARY KEY CLUSTERED 
(
	[GroupId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchiveSecurityGroups_GroupName] UNIQUE NONCLUSTERED 
(
	[GroupName] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ArchiveSecurityGroupUsers]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ArchiveSecurityGroupUsers](
	[GroupUserId] [int] IDENTITY(1,1) NOT NULL,
	[GroupId] [int] NOT NULL,
	[UserId] [int] NOT NULL,
	[AddedBy] [int] NULL,
	[AddedAt] [datetime] NOT NULL CONSTRAINT [DF_ArchiveSecurityGroupUsers_AddedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ArchiveSecurityGroupUsers] PRIMARY KEY CLUSTERED 
(
	[GroupUserId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ArchiveSecurityGroupUsers] UNIQUE NONCLUSTERED 
(
	[GroupId] ASC,
	[UserId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[AuditLog]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[AuditLog](
	[AuditId] [int] IDENTITY(1,1) NOT NULL,
	[EntityName] [nvarchar](100) NOT NULL,
	[EntityId] [int] NULL,
	[ActionType] [nvarchar](50) NOT NULL,
	[ActionDescription] [nvarchar](max) NULL,
	[PerformedBy] [int] NULL,
	[PerformedAt] [datetime] NOT NULL CONSTRAINT [DF_AuditLog_PerformedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_AuditLog] PRIMARY KEY CLUSTERED 
(
	[AuditId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
/****** Object:  Table [dbo].[DatabaseVersion]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[DatabaseVersion](
	[VersionId] [int] IDENTITY(1,1) NOT NULL,
	[VersionNo] [int] NOT NULL,
	[VersionName] [nvarchar](150) NOT NULL,
	[AppliedAt] [datetime] NOT NULL CONSTRAINT [DF_DatabaseVersion_AppliedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_DatabaseVersion] PRIMARY KEY CLUSTERED 
(
	[VersionId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ItemCategories]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ItemCategories](
	[CategoryId] [int] IDENTITY(1,1) NOT NULL,
	[CategoryCode] [nvarchar](50) NOT NULL,
	[CategoryName] [nvarchar](200) NOT NULL,
	[ParentCategoryId] [int] NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_ItemCategories_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ItemCategories_CreatedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ItemCategories] PRIMARY KEY CLUSTERED 
(
	[CategoryId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ItemCategories_CategoryCode] UNIQUE NONCLUSTERED 
(
	[CategoryCode] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[Items]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[Items](
	[ItemId] [int] IDENTITY(1,1) NOT NULL,
	[ItemCode] [nvarchar](50) NOT NULL,
	[ItemName] [nvarchar](200) NOT NULL,
	[CategoryId] [int] NULL,
	[UnitId] [int] NOT NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_Items_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_Items_CreatedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_Items] PRIMARY KEY CLUSTERED 
(
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_Items_ItemCode] UNIQUE NONCLUSTERED 
(
	[ItemCode] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ItemUnits]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[ItemUnits](
	[ItemUnitId] [int] IDENTITY(1,1) NOT NULL,
	[ItemId] [int] NOT NULL,
	[UnitId] [int] NOT NULL,
	[ConversionFactor] [decimal](18, 6) NOT NULL,
	[IsDefault] [bit] NOT NULL CONSTRAINT [DF_ItemUnits_IsDefault]  DEFAULT ((0)),
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_ItemUnits_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ItemUnits_CreatedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_ItemUnits] PRIMARY KEY CLUSTERED 
(
	[ItemUnitId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_ItemUnits_Item_Unit] UNIQUE NONCLUSTERED 
(
	[ItemId] ASC,
	[UnitId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[ReportHeaderSettings]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
SET ANSI_PADDING ON
GO
CREATE TABLE [dbo].[ReportHeaderSettings](
	[SettingId] [int] IDENTITY(1,1) NOT NULL,
	[CompanyName] [nvarchar](200) NOT NULL,
	[SystemName] [nvarchar](200) NULL,
	[ReportHeaderTitle] [nvarchar](200) NULL,
	[AddressLine] [nvarchar](300) NULL,
	[PhoneNumber] [nvarchar](100) NULL,
	[EmailAddress] [nvarchar](150) NULL,
	[FooterText] [nvarchar](500) NULL,
	[LogoImage] [varbinary](max) NULL,
	[HeaderImage] [varbinary](max) NULL,
	[LogoFileName] [nvarchar](250) NULL,
	[HeaderFileName] [nvarchar](250) NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_ReportHeaderSettings_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_ReportHeaderSettings_CreatedAt]  DEFAULT (getdate()),
	[UpdatedAt] [datetime] NULL,
 CONSTRAINT [PK_ReportHeaderSettings] PRIMARY KEY CLUSTERED 
(
	[SettingId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
SET ANSI_PADDING OFF
GO
/****** Object:  Table [dbo].[StockBalances]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[StockBalances](
	[StoreId] [int] NOT NULL,
	[ItemId] [int] NOT NULL,
	[Quantity] [decimal](18, 3) NOT NULL CONSTRAINT [DF_StockBalances_Quantity]  DEFAULT ((0)),
 CONSTRAINT [PK_StockBalances] PRIMARY KEY CLUSTERED 
(
	[StoreId] ASC,
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[Stores]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[Stores](
	[StoreId] [int] IDENTITY(1,1) NOT NULL,
	[StoreCode] [nvarchar](50) NOT NULL,
	[StoreName] [nvarchar](200) NOT NULL,
	[ParentStoreId] [int] NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_Stores_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_Stores_CreatedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_Stores] PRIMARY KEY CLUSTERED 
(
	[StoreId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_Stores_StoreCode] UNIQUE NONCLUSTERED 
(
	[StoreCode] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[TransactionAttachments]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
SET ANSI_PADDING ON
GO
CREATE TABLE [dbo].[TransactionAttachments](
	[AttachmentId] [int] IDENTITY(1,1) NOT NULL,
	[TransId] [int] NOT NULL,
	[FileName] [nvarchar](260) NOT NULL,
	[FileExtension] [nvarchar](20) NOT NULL,
	[FileData] [varbinary](max) NOT NULL,
	[UploadedBy] [int] NOT NULL,
	[UploadedAt] [datetime] NOT NULL CONSTRAINT [DF_TransactionAttachments_UploadedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_TransactionAttachments] PRIMARY KEY CLUSTERED 
(
	[AttachmentId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
SET ANSI_PADDING OFF
GO
/****** Object:  Table [dbo].[TransactionLines]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[TransactionLines](
	[LineId] [int] IDENTITY(1,1) NOT NULL,
	[TransId] [int] NOT NULL,
	[ItemId] [int] NOT NULL,
	[Quantity] [decimal](18, 3) NOT NULL,
	[UnitId] [int] NOT NULL,
	[ConversionFactor] [decimal](18, 6) NOT NULL,
	[BaseQuantity] [decimal](18, 3) NOT NULL,
 CONSTRAINT [PK_TransactionLines] PRIMARY KEY CLUSTERED 
(
	[LineId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[TransactionNumberCounters]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[TransactionNumberCounters](
	[TransYear] [int] NOT NULL,
	[TransType] [nvarchar](10) NOT NULL,
	[LastNumber] [int] NOT NULL CONSTRAINT [DF_TransactionNumberCounters_LastNumber]  DEFAULT ((0)),
 CONSTRAINT [PK_TransactionNumberCounters] PRIMARY KEY CLUSTERED 
(
	[TransYear] ASC,
	[TransType] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[Transactions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[Transactions](
	[TransId] [int] IDENTITY(1,1) NOT NULL,
	[TransNo] [nvarchar](50) NOT NULL,
	[TransType] [nvarchar](10) NOT NULL,
	[FromStoreId] [int] NULL,
	[ToStoreId] [int] NULL,
	[TransDate] [date] NOT NULL,
	[OrderedBy] [nvarchar](200) NULL,
	[Notes] [nvarchar](max) NULL,
	[IsOilChange] [bit] NOT NULL CONSTRAINT [DF_Transactions_IsOilChange] DEFAULT ((0)),
	[IsCancelled] [bit] NOT NULL CONSTRAINT [DF_Transactions_IsCancelled]  DEFAULT ((0)),
	[CancelledBy] [int] NULL,
	[CancelledAt] [datetime] NULL,
	[CancelReason] [nvarchar](500) NULL,
	[CreatedBy] [int] NOT NULL,
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_Transactions_CreatedAt]  DEFAULT (getdate()),
	[ModifiedBy] [int] NULL,
	[ModifiedAt] [datetime] NULL,
 CONSTRAINT [PK_Transactions] PRIMARY KEY CLUSTERED 
(
	[TransId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_Transactions_TransNo] UNIQUE NONCLUSTERED 
(
	[TransNo] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]

GO
/****** Object:  Table [dbo].[Units]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[Units](
	[UnitId] [int] IDENTITY(1,1) NOT NULL,
	[UnitName] [nvarchar](100) NOT NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_Units_IsActive]  DEFAULT ((1)),
 CONSTRAINT [PK_Units] PRIMARY KEY CLUSTERED 
(
	[UnitId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_Units_UnitName] UNIQUE NONCLUSTERED 
(
	[UnitName] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[UserPermissions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[UserPermissions](
	[PermissionId] [int] IDENTITY(1,1) NOT NULL,
	[UserId] [int] NOT NULL,
	[ScreenName] [nvarchar](100) NOT NULL,
	[CanView] [bit] NOT NULL CONSTRAINT [DF_UserPermissions_CanView]  DEFAULT ((0)),
	[CanAdd] [bit] NOT NULL CONSTRAINT [DF_UserPermissions_CanAdd]  DEFAULT ((0)),
	[CanEdit] [bit] NOT NULL CONSTRAINT [DF_UserPermissions_CanEdit]  DEFAULT ((0)),
	[CanDelete] [bit] NOT NULL CONSTRAINT [DF_UserPermissions_CanDelete]  DEFAULT ((0)),
	[CanPrint] [bit] NOT NULL CONSTRAINT [DF_UserPermissions_CanPrint]  DEFAULT ((0)),
 CONSTRAINT [PK_UserPermissions] PRIMARY KEY CLUSTERED 
(
	[PermissionId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_UserPermissions_User_Screen] UNIQUE NONCLUSTERED 
(
	[UserId] ASC,
	[ScreenName] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  Table [dbo].[Users]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE TABLE [dbo].[Users](
	[UserId] [int] IDENTITY(1,1) NOT NULL,
	[Username] [nvarchar](50) NOT NULL,
	[PasswordHash] [nvarchar](256) NOT NULL,
	[PasswordSalt] [nvarchar](100) NULL,
	[FullName] [nvarchar](150) NOT NULL,
	[IsActive] [bit] NOT NULL CONSTRAINT [DF_Users_IsActive]  DEFAULT ((1)),
	[CreatedAt] [datetime] NOT NULL CONSTRAINT [DF_Users_CreatedAt]  DEFAULT (getdate()),
 CONSTRAINT [PK_Users] PRIMARY KEY CLUSTERED 
(
	[UserId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY],
 CONSTRAINT [UQ_Users_Username] UNIQUE NONCLUSTERED 
(
	[Username] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
) ON [PRIMARY]

GO
/****** Object:  View [dbo].[vw_ItemCategoryPaths]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE VIEW [dbo].[vw_ItemCategoryPaths]
AS
WITH CategoryTree AS
(
    SELECT
        CategoryId,
        CategoryCode,
        CategoryName,
        ParentCategoryId,
        CAST(CategoryName AS NVARCHAR(MAX)) AS CategoryPath,
        IsActive,
        0 AS LevelNo
    FROM dbo.ItemCategories
    WHERE ParentCategoryId IS NULL

    UNION ALL

    SELECT
        C.CategoryId,
        C.CategoryCode,
        C.CategoryName,
        C.ParentCategoryId,
        CAST(CT.CategoryPath + N' / ' + C.CategoryName AS NVARCHAR(MAX)) AS CategoryPath,
        C.IsActive,
        CT.LevelNo + 1 AS LevelNo
    FROM dbo.ItemCategories C
    INNER JOIN CategoryTree CT ON CT.CategoryId = C.ParentCategoryId
)
SELECT
    CT.CategoryId,
    CT.CategoryCode,
    CT.CategoryName,
    CT.ParentCategoryId,
    CT.CategoryPath,
    CT.IsActive,
    CT.LevelNo,
    CASE
        WHEN EXISTS
        (
            SELECT 1
            FROM dbo.ItemCategories C
            WHERE C.ParentCategoryId = CT.CategoryId
        )
        THEN CAST(1 AS BIT)
        ELSE CAST(0 AS BIT)
    END AS IsGroupCategory
FROM CategoryTree CT;
GO
/****** Object:  View [dbo].[vw_StorePaths]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE VIEW [dbo].[vw_StorePaths]
AS
WITH StoreTree AS
(
    SELECT
        StoreId,
        StoreCode,
        StoreName,
        ParentStoreId,
        CAST(StoreName AS NVARCHAR(MAX)) AS StorePath,
        IsActive,
        0 AS LevelNo
    FROM dbo.Stores
    WHERE ParentStoreId IS NULL

    UNION ALL

    SELECT
        S.StoreId,
        S.StoreCode,
        S.StoreName,
        S.ParentStoreId,
        CAST(ST.StorePath + N' / ' + S.StoreName AS NVARCHAR(MAX)) AS StorePath,
        S.IsActive,
        ST.LevelNo + 1 AS LevelNo
    FROM dbo.Stores S
    INNER JOIN StoreTree ST ON ST.StoreId = S.ParentStoreId
)
SELECT
    ST.StoreId,
    ST.StoreCode,
    ST.StoreName,
    ST.ParentStoreId,
    ST.StorePath,
    ST.IsActive,
    ST.LevelNo,

    CASE
        WHEN ST.ParentStoreId IS NULL
             OR EXISTS
             (
                 SELECT 1
                 FROM dbo.Stores C
                 WHERE C.ParentStoreId = ST.StoreId
             )
        THEN CAST(1 AS BIT)
        ELSE CAST(0 AS BIT)
    END AS IsGroupStore,

    CASE
        WHEN ST.ParentStoreId IS NOT NULL
             AND NOT EXISTS
             (
                 SELECT 1
                 FROM dbo.Stores C
                 WHERE C.ParentStoreId = ST.StoreId
             )
        THEN CAST(1 AS BIT)
        ELSE CAST(0 AS BIT)
    END AS IsLeafStore
FROM StoreTree ST;
GO
/****** Object:  View [dbo].[vw_StockBalancesDetailed]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE VIEW [dbo].[vw_StockBalancesDetailed]
AS
SELECT
    SB.StoreId,
    SP.StorePath,
    SP.StoreName,
    SB.ItemId,
    I.ItemCode,
    I.ItemName,
    I.CategoryId,
    CP.CategoryPath,
    I.UnitId,
    U.UnitName,
    SB.Quantity
FROM dbo.StockBalances SB
INNER JOIN dbo.vw_StorePaths SP ON SP.StoreId = SB.StoreId
INNER JOIN dbo.Items I ON I.ItemId = SB.ItemId
LEFT JOIN dbo.vw_ItemCategoryPaths CP ON CP.CategoryId = I.CategoryId
INNER JOIN dbo.Units U ON U.UnitId = I.UnitId;
GO
/****** Object:  View [dbo].[vw_TransactionSummary]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE VIEW [dbo].[vw_TransactionSummary]
AS
SELECT
    T.TransId,
    T.TransNo,
    T.TransType,
    CASE T.TransType
        WHEN 'IN' THEN N'قبض'
        WHEN 'OUT' THEN N'صرف'
        WHEN 'TRANSFER' THEN N'تحويل'
        ELSE T.TransType
    END AS TransTypeName,
    T.TransDate,

    T.FromStoreId,
    FSP.StorePath AS FromStorePath,

    T.ToStoreId,
    TSP.StorePath AS ToStorePath,

    T.OrderedBy,
    T.Notes,
    T.IsCancelled,
    CASE
        WHEN T.IsCancelled = 1 THEN N'ملغاة'
        ELSE N'نشطة'
    END AS StatusText,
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

    (
        SELECT COUNT(1)
        FROM dbo.TransactionAttachments A
        WHERE A.TransId = T.TransId
    ) AS AttachmentsCount

FROM dbo.Transactions T
LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
INNER JOIN dbo.Users CU ON CU.UserId = T.CreatedBy
LEFT JOIN dbo.Users MU ON MU.UserId = T.ModifiedBy
LEFT JOIN dbo.TransactionLines L ON L.TransId = T.TransId
GROUP BY
    T.TransId,
    T.TransNo,
    T.TransType,
    T.TransDate,
    T.FromStoreId,
    FSP.StorePath,
    T.ToStoreId,
    TSP.StorePath,
    T.OrderedBy,
    T.Notes,
    T.IsCancelled,
    T.CancelledAt,
    T.CancelReason,
    T.CreatedBy,
    CU.FullName,
    T.CreatedAt,
    T.ModifiedBy,
    MU.FullName,
    T.ModifiedAt;
GO
/****** Object:  UserDefinedFunction [dbo].[ufn_ArchiveFolderPermission_Effective]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE FUNCTION [dbo].[ufn_ArchiveFolderPermission_Effective]
(
    @FolderId INT,
    @UserId INT
)
RETURNS TABLE
AS
RETURN
(
    WITH FolderParents AS
    (
        SELECT
            F.FolderId,
            F.ParentFolderId,
            CAST(0 AS INT) AS Depth
        FROM dbo.ArchiveFolders F
        WHERE F.FolderId = @FolderId
          AND F.IsDeleted = 0

        UNION ALL

        SELECT
            P.FolderId,
            P.ParentFolderId,
            FP.Depth + 1
        FROM dbo.ArchiveFolders P
        INNER JOIN FolderParents FP ON FP.ParentFolderId = P.FolderId
        WHERE P.IsDeleted = 0
    ),
    UserPrincipals AS
    (
        SELECT N'USER' AS PrincipalType, @UserId AS PrincipalId

        UNION ALL

        SELECT N'GROUP', GU.GroupId
        FROM dbo.ArchiveSecurityGroupUsers GU
        INNER JOIN dbo.ArchiveSecurityGroups G ON G.GroupId = GU.GroupId
        WHERE GU.UserId = @UserId
          AND G.IsActive = 1
    ),
    MatchingPermissions AS
    (
        SELECT P.*
        FROM dbo.ArchiveFolderPermissionsAdvanced P
        INNER JOIN FolderParents FP ON FP.FolderId = P.FolderId
        INNER JOIN UserPrincipals UP
            ON UP.PrincipalType = P.PrincipalType
           AND UP.PrincipalId = P.PrincipalId
        WHERE
            (
                P.FolderId = @FolderId
                OR P.ApplyToChildren = 1
            )
    ),
    Aggregated AS
    (
        SELECT
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanViewFolder = 1 THEN 1 ELSE 0 END) AS AllowViewFolder,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanViewDocuments = 1 THEN 1 ELSE 0 END) AS AllowViewDocuments,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanOpenFiles = 1 THEN 1 ELSE 0 END) AS AllowOpenFiles,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanAddDocuments = 1 THEN 1 ELSE 0 END) AS AllowAddDocuments,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanEditDocuments = 1 THEN 1 ELSE 0 END) AS AllowEditDocuments,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanDeleteDocuments = 1 THEN 1 ELSE 0 END) AS AllowDeleteDocuments,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanPrintDocuments = 1 THEN 1 ELSE 0 END) AS AllowPrintDocuments,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanGrantPermission = 1 THEN 1 ELSE 0 END) AS AllowGrantPermission,
            MAX(CASE WHEN PermissionMode = N'ALLOW' AND CanCreateSubFolders = 1 THEN 1 ELSE 0 END) AS AllowCreateSubFolders,

            MAX(CASE WHEN PermissionMode = N'DENY' AND CanViewFolder = 1 THEN 1 ELSE 0 END) AS DenyViewFolder,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanViewDocuments = 1 THEN 1 ELSE 0 END) AS DenyViewDocuments,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanOpenFiles = 1 THEN 1 ELSE 0 END) AS DenyOpenFiles,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanAddDocuments = 1 THEN 1 ELSE 0 END) AS DenyAddDocuments,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanEditDocuments = 1 THEN 1 ELSE 0 END) AS DenyEditDocuments,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanDeleteDocuments = 1 THEN 1 ELSE 0 END) AS DenyDeleteDocuments,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanPrintDocuments = 1 THEN 1 ELSE 0 END) AS DenyPrintDocuments,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanGrantPermission = 1 THEN 1 ELSE 0 END) AS DenyGrantPermission,
            MAX(CASE WHEN PermissionMode = N'DENY' AND CanCreateSubFolders = 1 THEN 1 ELSE 0 END) AS DenyCreateSubFolders
        FROM MatchingPermissions
    )
    SELECT
        @FolderId AS FolderId,
        @UserId AS UserId,

        CAST(CASE WHEN ISNULL(DenyViewFolder, 0) = 1 THEN 0 ELSE ISNULL(AllowViewFolder, 0) END AS BIT) AS CanViewFolder,
        CAST(CASE WHEN ISNULL(DenyViewDocuments, 0) = 1 THEN 0 ELSE ISNULL(AllowViewDocuments, 0) END AS BIT) AS CanViewDocuments,
        CAST(CASE WHEN ISNULL(DenyOpenFiles, 0) = 1 THEN 0 ELSE ISNULL(AllowOpenFiles, 0) END AS BIT) AS CanOpenFiles,
        CAST(CASE WHEN ISNULL(DenyAddDocuments, 0) = 1 THEN 0 ELSE ISNULL(AllowAddDocuments, 0) END AS BIT) AS CanAddDocuments,
        CAST(CASE WHEN ISNULL(DenyEditDocuments, 0) = 1 THEN 0 ELSE ISNULL(AllowEditDocuments, 0) END AS BIT) AS CanEditDocuments,
        CAST(CASE WHEN ISNULL(DenyDeleteDocuments, 0) = 1 THEN 0 ELSE ISNULL(AllowDeleteDocuments, 0) END AS BIT) AS CanDeleteDocuments,
        CAST(CASE WHEN ISNULL(DenyPrintDocuments, 0) = 1 THEN 0 ELSE ISNULL(AllowPrintDocuments, 0) END AS BIT) AS CanPrintDocuments,
        CAST(CASE WHEN ISNULL(DenyGrantPermission, 0) = 1 THEN 0 ELSE ISNULL(AllowGrantPermission, 0) END AS BIT) AS CanGrantPermission,
        CAST(CASE WHEN ISNULL(DenyCreateSubFolders, 0) = 1 THEN 0 ELSE ISNULL(AllowCreateSubFolders, 0) END AS BIT) AS CanCreateSubFolders
    FROM Aggregated
);

GO
/****** Object:  Index [IX_AnnualInventoryAudit_Inventory]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_AnnualInventoryAudit_Inventory] ON [dbo].[AnnualInventoryAudit]
(
	[InventoryId] ASC,
	[PerformedAt] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_AnnualInventoryLines_Inventory_Status]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_AnnualInventoryLines_Inventory_Status] ON [dbo].[AnnualInventoryLines]
(
	[InventoryId] ASC,
	[LineStatus] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_AnnualInventoryLines_Item]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_AnnualInventoryLines_Item] ON [dbo].[AnnualInventoryLines]
(
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_AnnualInventorySessions_Status_Date]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_AnnualInventorySessions_Status_Date] ON [dbo].[AnnualInventorySessions]
(
	[Status] ASC,
	[InventoryDate] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [UX_AnnualInventorySessions_Year_Store_NotCancelled]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE UNIQUE NONCLUSTERED INDEX [UX_AnnualInventorySessions_Year_Store_NotCancelled] ON [dbo].[AnnualInventorySessions]
(
	[InventoryYear] ASC,
	[StoreId] ASC
)
WHERE ([Status]<>N'CANCELLED')
WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, IGNORE_DUP_KEY = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_ArchiveDocumentFiles_Document]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveDocumentFiles_Document] ON [dbo].[ArchiveDocumentFiles]
(
	[DocumentId] ASC,
	[IsPrimary] ASC,
	[FileId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_ArchiveDocumentPermissions_User]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveDocumentPermissions_User] ON [dbo].[ArchiveDocumentPermissions]
(
	[UserId] ASC,
	[DocumentId] ASC
)
INCLUDE ( 	[CanView],
	[CanEdit],
	[CanDelete]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_ArchiveDocuments_Folder]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveDocuments_Folder] ON [dbo].[ArchiveDocuments]
(
	[IsDeleted] ASC,
	[FolderId] ASC,
	[DocumentDate] ASC
)
INCLUDE ( 	[DocumentNo],
	[DocumentType],
	[ConfidentialityLevel],
	[Title],
	[EntityName]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_ArchiveDocuments_Search]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveDocuments_Search] ON [dbo].[ArchiveDocuments]
(
	[IsDeleted] ASC,
	[DocumentDate] ASC,
	[DocumentDirection] ASC,
	[ConfidentialityLevel] ASC
)
INCLUDE ( 	[DocumentNo],
	[DocumentType],
	[ReferenceNo],
	[EntityName],
	[Title],
	[OwnerUserId],
	[CreatedBy]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_ArchiveFolderPermissions_User]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveFolderPermissions_User] ON [dbo].[ArchiveFolderPermissions]
(
	[UserId] ASC,
	[FolderId] ASC
)
INCLUDE ( 	[CanView],
	[CanAdd],
	[CanEdit],
	[CanDelete],
	[CanGrant]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_AFPA_Folder]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_AFPA_Folder] ON [dbo].[ArchiveFolderPermissionsAdvanced]
(
	[FolderId] ASC,
	[PrincipalType] ASC,
	[PrincipalId] ASC,
	[PermissionMode] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_ArchiveFolders_Parent]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ArchiveFolders_Parent] ON [dbo].[ArchiveFolders]
(
	[IsDeleted] ASC,
	[ParentFolderId] ASC,
	[FolderName] ASC
)
INCLUDE ( 	[FolderPath],
	[ConfidentialityLevel],
	[CreatedBy]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_ASGU_User]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ASGU_User] ON [dbo].[ArchiveSecurityGroupUsers]
(
	[UserId] ASC,
	[GroupId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_ItemCategories_ParentCategoryId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_ItemCategories_ParentCategoryId] ON [dbo].[ItemCategories]
(
	[ParentCategoryId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_Items_CategoryId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Items_CategoryId] ON [dbo].[Items]
(
	[CategoryId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Items_ItemName]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Items_ItemName] ON [dbo].[Items]
(
	[ItemName] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Items_Report_Active_Name]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Items_Report_Active_Name] ON [dbo].[Items]
(
	[IsActive] ASC,
	[ItemName] ASC,
	[ItemId] ASC
)
INCLUDE ( 	[ItemCode],
	[CategoryId],
	[UnitId]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [UX_ItemUnits_OneDefaultPerItem]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE UNIQUE NONCLUSTERED INDEX [UX_ItemUnits_OneDefaultPerItem] ON [dbo].[ItemUnits]
(
	[ItemId] ASC
)
WHERE ([IsDefault]=(1))
WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, IGNORE_DUP_KEY = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_StockBalances_ItemId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_StockBalances_ItemId] ON [dbo].[StockBalances]
(
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_StockBalances_Report_Store_Item]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_StockBalances_Report_Store_Item] ON [dbo].[StockBalances]
(
	[StoreId] ASC,
	[ItemId] ASC
)
INCLUDE ( 	[Quantity]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_Stores_ParentStoreId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Stores_ParentStoreId] ON [dbo].[Stores]
(
	[ParentStoreId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Stores_Report_Active_Parent]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Stores_Report_Active_Parent] ON [dbo].[Stores]
(
	[IsActive] ASC,
	[ParentStoreId] ASC,
	[StoreId] ASC
)
INCLUDE ( 	[StoreCode],
	[StoreName]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionAttachments_TransId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionAttachments_TransId] ON [dbo].[TransactionAttachments]
(
	[TransId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionLines_ItemId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionLines_ItemId] ON [dbo].[TransactionLines]
(
	[ItemId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionLines_ItemId_TransId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionLines_ItemId_TransId] ON [dbo].[TransactionLines]
(
	[ItemId] ASC,
	[TransId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionLines_Report_Item_Trans]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionLines_Report_Item_Trans] ON [dbo].[TransactionLines]
(
	[ItemId] ASC,
	[TransId] ASC
)
INCLUDE ( 	[UnitId],
	[Quantity],
	[ConversionFactor],
	[BaseQuantity]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionLines_Report_Trans]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionLines_Report_Trans] ON [dbo].[TransactionLines]
(
	[TransId] ASC
)
INCLUDE ( 	[ItemId],
	[UnitId],
	[Quantity],
	[ConversionFactor],
	[BaseQuantity]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_TransactionLines_TransId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_TransactionLines_TransId] ON [dbo].[TransactionLines]
(
	[TransId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_Transactions_FromStoreId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_FromStoreId] ON [dbo].[Transactions]
(
	[FromStoreId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Transactions_Report_Date_Cancel_Stores]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_Report_Date_Cancel_Stores] ON [dbo].[Transactions]
(
	[TransDate] ASC,
	[IsCancelled] ASC,
	[FromStoreId] ASC,
	[ToStoreId] ASC,
	[TransId] ASC
)
INCLUDE ( 	[TransNo],
	[TransType],
	[OrderedBy],
	[Notes]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Transactions_Report_Date_Type_Cancel]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_Report_Date_Type_Cancel] ON [dbo].[Transactions]
(
	[TransDate] ASC,
	[TransType] ASC,
	[IsCancelled] ASC,
	[TransId] ASC
)
INCLUDE ( 	[TransNo],
	[FromStoreId],
	[ToStoreId],
	[OrderedBy],
	[Notes],
	[CreatedBy],
	[CreatedAt]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Transactions_Report_Stores_Date]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_Report_Stores_Date] ON [dbo].[Transactions]
(
	[FromStoreId] ASC,
	[ToStoreId] ASC,
	[TransDate] ASC,
	[IsCancelled] ASC,
	[TransId] ASC
)
INCLUDE ( 	[TransNo],
	[TransType],
	[OrderedBy],
	[Notes]) WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_Transactions_ToStoreId]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_ToStoreId] ON [dbo].[Transactions]
(
	[ToStoreId] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
/****** Object:  Index [IX_Transactions_TransDate]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_TransDate] ON [dbo].[Transactions]
(
	[TransDate] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
SET ANSI_PADDING ON

GO
/****** Object:  Index [IX_Transactions_TransType_TransDate]    Script Date: 05/12/2026 06:27:10 م ******/
CREATE NONCLUSTERED INDEX [IX_Transactions_TransType_TransDate] ON [dbo].[Transactions]
(
	[TransType] ASC,
	[TransDate] ASC
)WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, SORT_IN_TEMPDB = OFF, DROP_EXISTING = OFF, ONLINE = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON) ON [PRIMARY]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] ADD  CONSTRAINT [DF_ArchiveDocumentPermissions_CanView]  DEFAULT ((1)) FOR [CanView]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] ADD  CONSTRAINT [DF_ArchiveDocumentPermissions_CanEdit]  DEFAULT ((0)) FOR [CanEdit]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] ADD  CONSTRAINT [DF_ArchiveDocumentPermissions_CanDelete]  DEFAULT ((0)) FOR [CanDelete]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] ADD  CONSTRAINT [DF_ArchiveDocumentPermissions_GrantedAt]  DEFAULT (getdate()) FOR [GrantedAt]
GO
ALTER TABLE [dbo].[AnnualInventoryAudit]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryAudit_Sessions] FOREIGN KEY([InventoryId])
REFERENCES [dbo].[AnnualInventorySessions] ([InventoryId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[AnnualInventoryAudit] CHECK CONSTRAINT [FK_AnnualInventoryAudit_Sessions]
GO
ALTER TABLE [dbo].[AnnualInventoryAudit]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryAudit_Users] FOREIGN KEY([PerformedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventoryAudit] CHECK CONSTRAINT [FK_AnnualInventoryAudit_Users]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryLines_CountedBy] FOREIGN KEY([CountedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [FK_AnnualInventoryLines_CountedBy]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryLines_Items] FOREIGN KEY([ItemId])
REFERENCES [dbo].[Items] ([ItemId])
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [FK_AnnualInventoryLines_Items]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryLines_Sessions] FOREIGN KEY([InventoryId])
REFERENCES [dbo].[AnnualInventorySessions] ([InventoryId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [FK_AnnualInventoryLines_Sessions]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryLines_Units] FOREIGN KEY([UnitId])
REFERENCES [dbo].[Units] ([UnitId])
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [FK_AnnualInventoryLines_Units]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventoryLines_UpdatedBy] FOREIGN KEY([UpdatedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [FK_AnnualInventoryLines_UpdatedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_AdjustmentInTrans] FOREIGN KEY([AdjustmentInTransId])
REFERENCES [dbo].[Transactions] ([TransId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_AdjustmentInTrans]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_AdjustmentOutTrans] FOREIGN KEY([AdjustmentOutTransId])
REFERENCES [dbo].[Transactions] ([TransId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_AdjustmentOutTrans]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_ApprovedBy] FOREIGN KEY([ApprovedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_ApprovedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_CancelledBy] FOREIGN KEY([CancelledBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_CancelledBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_ClosedBy] FOREIGN KEY([ClosedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_ClosedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_CreatedBy] FOREIGN KEY([CreatedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_CreatedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_ReviewedBy] FOREIGN KEY([ReviewedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_ReviewedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_StartedBy] FOREIGN KEY([StartedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_StartedBy]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [FK_AnnualInventorySessions_Stores] FOREIGN KEY([StoreId])
REFERENCES [dbo].[Stores] ([StoreId])
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [FK_AnnualInventorySessions_Stores]
GO
ALTER TABLE [dbo].[ArchiveDocumentAudit]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocumentAudit_Document] FOREIGN KEY([DocumentId])
REFERENCES [dbo].[ArchiveDocuments] ([DocumentId])
GO
ALTER TABLE [dbo].[ArchiveDocumentAudit] CHECK CONSTRAINT [FK_ArchiveDocumentAudit_Document]
GO
ALTER TABLE [dbo].[ArchiveDocumentFiles]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocumentFiles_Document] FOREIGN KEY([DocumentId])
REFERENCES [dbo].[ArchiveDocuments] ([DocumentId])
GO
ALTER TABLE [dbo].[ArchiveDocumentFiles] CHECK CONSTRAINT [FK_ArchiveDocumentFiles_Document]
GO
ALTER TABLE [dbo].[ArchiveDocumentFiles]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocumentFiles_UploadedBy] FOREIGN KEY([UploadedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveDocumentFiles] CHECK CONSTRAINT [FK_ArchiveDocumentFiles_UploadedBy]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocumentPermissions_Document] FOREIGN KEY([DocumentId])
REFERENCES [dbo].[ArchiveDocuments] ([DocumentId])
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] CHECK CONSTRAINT [FK_ArchiveDocumentPermissions_Document]
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocumentPermissions_User] FOREIGN KEY([UserId])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveDocumentPermissions] CHECK CONSTRAINT [FK_ArchiveDocumentPermissions_User]
GO
ALTER TABLE [dbo].[ArchiveDocuments]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocuments_CreatedBy] FOREIGN KEY([CreatedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveDocuments] CHECK CONSTRAINT [FK_ArchiveDocuments_CreatedBy]
GO
ALTER TABLE [dbo].[ArchiveDocuments]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocuments_Folder] FOREIGN KEY([FolderId])
REFERENCES [dbo].[ArchiveFolders] ([FolderId])
GO
ALTER TABLE [dbo].[ArchiveDocuments] CHECK CONSTRAINT [FK_ArchiveDocuments_Folder]
GO
ALTER TABLE [dbo].[ArchiveDocuments]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveDocuments_OwnerUser] FOREIGN KEY([OwnerUserId])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveDocuments] CHECK CONSTRAINT [FK_ArchiveDocuments_OwnerUser]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissions]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveFolderPermissions_Folder] FOREIGN KEY([FolderId])
REFERENCES [dbo].[ArchiveFolders] ([FolderId])
GO
ALTER TABLE [dbo].[ArchiveFolderPermissions] CHECK CONSTRAINT [FK_ArchiveFolderPermissions_Folder]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissions]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveFolderPermissions_User] FOREIGN KEY([UserId])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveFolderPermissions] CHECK CONSTRAINT [FK_ArchiveFolderPermissions_User]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced]  WITH CHECK ADD  CONSTRAINT [FK_AFPA_Folder] FOREIGN KEY([FolderId])
REFERENCES [dbo].[ArchiveFolders] ([FolderId])
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced] CHECK CONSTRAINT [FK_AFPA_Folder]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced]  WITH CHECK ADD  CONSTRAINT [FK_AFPA_Template] FOREIGN KEY([TemplateId])
REFERENCES [dbo].[ArchivePermissionTemplates] ([TemplateId])
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced] CHECK CONSTRAINT [FK_AFPA_Template]
GO
ALTER TABLE [dbo].[ArchiveFolders]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveFolders_CreatedBy] FOREIGN KEY([CreatedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveFolders] CHECK CONSTRAINT [FK_ArchiveFolders_CreatedBy]
GO
ALTER TABLE [dbo].[ArchiveFolders]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveFolders_Parent] FOREIGN KEY([ParentFolderId])
REFERENCES [dbo].[ArchiveFolders] ([FolderId])
GO
ALTER TABLE [dbo].[ArchiveFolders] CHECK CONSTRAINT [FK_ArchiveFolders_Parent]
GO
ALTER TABLE [dbo].[ArchiveSecurityGroupUsers]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveSecurityGroupUsers_Group] FOREIGN KEY([GroupId])
REFERENCES [dbo].[ArchiveSecurityGroups] ([GroupId])
GO
ALTER TABLE [dbo].[ArchiveSecurityGroupUsers] CHECK CONSTRAINT [FK_ArchiveSecurityGroupUsers_Group]
GO
ALTER TABLE [dbo].[ArchiveSecurityGroupUsers]  WITH CHECK ADD  CONSTRAINT [FK_ArchiveSecurityGroupUsers_User] FOREIGN KEY([UserId])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[ArchiveSecurityGroupUsers] CHECK CONSTRAINT [FK_ArchiveSecurityGroupUsers_User]
GO
ALTER TABLE [dbo].[AuditLog]  WITH CHECK ADD  CONSTRAINT [FK_AuditLog_Users] FOREIGN KEY([PerformedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[AuditLog] CHECK CONSTRAINT [FK_AuditLog_Users]
GO
ALTER TABLE [dbo].[ItemCategories]  WITH CHECK ADD  CONSTRAINT [FK_ItemCategories_Parent] FOREIGN KEY([ParentCategoryId])
REFERENCES [dbo].[ItemCategories] ([CategoryId])
GO
ALTER TABLE [dbo].[ItemCategories] CHECK CONSTRAINT [FK_ItemCategories_Parent]
GO
ALTER TABLE [dbo].[Items]  WITH CHECK ADD  CONSTRAINT [FK_Items_ItemCategories] FOREIGN KEY([CategoryId])
REFERENCES [dbo].[ItemCategories] ([CategoryId])
GO
ALTER TABLE [dbo].[Items] CHECK CONSTRAINT [FK_Items_ItemCategories]
GO
ALTER TABLE [dbo].[Items]  WITH CHECK ADD  CONSTRAINT [FK_Items_Units] FOREIGN KEY([UnitId])
REFERENCES [dbo].[Units] ([UnitId])
GO
ALTER TABLE [dbo].[Items] CHECK CONSTRAINT [FK_Items_Units]
GO
ALTER TABLE [dbo].[ItemUnits]  WITH CHECK ADD  CONSTRAINT [FK_ItemUnits_Items] FOREIGN KEY([ItemId])
REFERENCES [dbo].[Items] ([ItemId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[ItemUnits] CHECK CONSTRAINT [FK_ItemUnits_Items]
GO
ALTER TABLE [dbo].[ItemUnits]  WITH CHECK ADD  CONSTRAINT [FK_ItemUnits_Units] FOREIGN KEY([UnitId])
REFERENCES [dbo].[Units] ([UnitId])
GO
ALTER TABLE [dbo].[ItemUnits] CHECK CONSTRAINT [FK_ItemUnits_Units]
GO
ALTER TABLE [dbo].[StockBalances]  WITH CHECK ADD  CONSTRAINT [FK_StockBalances_Items] FOREIGN KEY([ItemId])
REFERENCES [dbo].[Items] ([ItemId])
GO
ALTER TABLE [dbo].[StockBalances] CHECK CONSTRAINT [FK_StockBalances_Items]
GO
ALTER TABLE [dbo].[StockBalances]  WITH CHECK ADD  CONSTRAINT [FK_StockBalances_Stores] FOREIGN KEY([StoreId])
REFERENCES [dbo].[Stores] ([StoreId])
GO
ALTER TABLE [dbo].[StockBalances] CHECK CONSTRAINT [FK_StockBalances_Stores]
GO
ALTER TABLE [dbo].[Stores]  WITH CHECK ADD  CONSTRAINT [FK_Stores_Parent] FOREIGN KEY([ParentStoreId])
REFERENCES [dbo].[Stores] ([StoreId])
GO
ALTER TABLE [dbo].[Stores] CHECK CONSTRAINT [FK_Stores_Parent]
GO
ALTER TABLE [dbo].[TransactionAttachments]  WITH CHECK ADD  CONSTRAINT [FK_TransactionAttachments_Transactions] FOREIGN KEY([TransId])
REFERENCES [dbo].[Transactions] ([TransId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[TransactionAttachments] CHECK CONSTRAINT [FK_TransactionAttachments_Transactions]
GO
ALTER TABLE [dbo].[TransactionAttachments]  WITH CHECK ADD  CONSTRAINT [FK_TransactionAttachments_Users] FOREIGN KEY([UploadedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[TransactionAttachments] CHECK CONSTRAINT [FK_TransactionAttachments_Users]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [FK_TransactionLines_Items] FOREIGN KEY([ItemId])
REFERENCES [dbo].[Items] ([ItemId])
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [FK_TransactionLines_Items]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [FK_TransactionLines_Transactions] FOREIGN KEY([TransId])
REFERENCES [dbo].[Transactions] ([TransId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [FK_TransactionLines_Transactions]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [FK_TransactionLines_Units] FOREIGN KEY([UnitId])
REFERENCES [dbo].[Units] ([UnitId])
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [FK_TransactionLines_Units]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [FK_Transactions_CancelledBy] FOREIGN KEY([CancelledBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [FK_Transactions_CancelledBy]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [FK_Transactions_CreatedBy] FOREIGN KEY([CreatedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [FK_Transactions_CreatedBy]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [FK_Transactions_FromStore] FOREIGN KEY([FromStoreId])
REFERENCES [dbo].[Stores] ([StoreId])
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [FK_Transactions_FromStore]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [FK_Transactions_ModifiedBy] FOREIGN KEY([ModifiedBy])
REFERENCES [dbo].[Users] ([UserId])
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [FK_Transactions_ModifiedBy]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [FK_Transactions_ToStore] FOREIGN KEY([ToStoreId])
REFERENCES [dbo].[Stores] ([StoreId])
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [FK_Transactions_ToStore]
GO
ALTER TABLE [dbo].[UserPermissions]  WITH CHECK ADD  CONSTRAINT [FK_UserPermissions_Users] FOREIGN KEY([UserId])
REFERENCES [dbo].[Users] ([UserId])
ON DELETE CASCADE
GO
ALTER TABLE [dbo].[UserPermissions] CHECK CONSTRAINT [FK_UserPermissions_Users]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [CK_AnnualInventoryLines_CountedQuantity] CHECK  (([CountedQuantity] IS NULL OR [CountedQuantity]>=(0)))
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [CK_AnnualInventoryLines_CountedQuantity]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [CK_AnnualInventoryLines_LineStatus] CHECK  (([LineStatus]=N'SHORT' OR [LineStatus]=N'EXCESS' OR [LineStatus]=N'MATCH' OR [LineStatus]=N'NOT_COUNTED'))
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [CK_AnnualInventoryLines_LineStatus]
GO
ALTER TABLE [dbo].[AnnualInventoryLines]  WITH CHECK ADD  CONSTRAINT [CK_AnnualInventoryLines_SystemQuantity] CHECK  (([SystemQuantity]>=(0)))
GO
ALTER TABLE [dbo].[AnnualInventoryLines] CHECK CONSTRAINT [CK_AnnualInventoryLines_SystemQuantity]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [CK_AnnualInventorySessions_Status] CHECK  (([Status]=N'CANCELLED' OR [Status]=N'CLOSED' OR [Status]=N'REVIEW' OR [Status]=N'COUNTING' OR [Status]=N'DRAFT'))
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [CK_AnnualInventorySessions_Status]
GO
ALTER TABLE [dbo].[AnnualInventorySessions]  WITH CHECK ADD  CONSTRAINT [CK_AnnualInventorySessions_Year] CHECK  (([InventoryYear]>=(2000) AND [InventoryYear]<=(2100)))
GO
ALTER TABLE [dbo].[AnnualInventorySessions] CHECK CONSTRAINT [CK_AnnualInventorySessions_Year]
GO
ALTER TABLE [dbo].[ArchiveDocuments]  WITH CHECK ADD  CONSTRAINT [CK_ArchiveDocuments_Confidentiality] CHECK  (([ConfidentialityLevel]=(3) OR [ConfidentialityLevel]=(2) OR [ConfidentialityLevel]=(1) OR [ConfidentialityLevel]=(0)))
GO
ALTER TABLE [dbo].[ArchiveDocuments] CHECK CONSTRAINT [CK_ArchiveDocuments_Confidentiality]
GO
ALTER TABLE [dbo].[ArchiveDocuments]  WITH CHECK ADD  CONSTRAINT [CK_ArchiveDocuments_Direction] CHECK  (([DocumentDirection]=(2) OR [DocumentDirection]=(1) OR [DocumentDirection]=(0)))
GO
ALTER TABLE [dbo].[ArchiveDocuments] CHECK CONSTRAINT [CK_ArchiveDocuments_Direction]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced]  WITH CHECK ADD  CONSTRAINT [CK_AFPA_PermissionMode] CHECK  (([PermissionMode]=N'DENY' OR [PermissionMode]=N'ALLOW'))
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced] CHECK CONSTRAINT [CK_AFPA_PermissionMode]
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced]  WITH CHECK ADD  CONSTRAINT [CK_AFPA_PrincipalType] CHECK  (([PrincipalType]=N'GROUP' OR [PrincipalType]=N'USER'))
GO
ALTER TABLE [dbo].[ArchiveFolderPermissionsAdvanced] CHECK CONSTRAINT [CK_AFPA_PrincipalType]
GO
ALTER TABLE [dbo].[ArchiveFolders]  WITH CHECK ADD  CONSTRAINT [CK_ArchiveFolders_Confidentiality] CHECK  (([ConfidentialityLevel]=(3) OR [ConfidentialityLevel]=(2) OR [ConfidentialityLevel]=(1) OR [ConfidentialityLevel]=(0)))
GO
ALTER TABLE [dbo].[ArchiveFolders] CHECK CONSTRAINT [CK_ArchiveFolders_Confidentiality]
GO
ALTER TABLE [dbo].[ItemUnits]  WITH CHECK ADD  CONSTRAINT [CK_ItemUnits_ConversionFactor_Positive] CHECK  (([ConversionFactor]>(0)))
GO
ALTER TABLE [dbo].[ItemUnits] CHECK CONSTRAINT [CK_ItemUnits_ConversionFactor_Positive]
GO
ALTER TABLE [dbo].[StockBalances]  WITH CHECK ADD  CONSTRAINT [CK_StockBalances_Quantity_NonNegative] CHECK  (([Quantity]>=(0)))
GO
ALTER TABLE [dbo].[StockBalances] CHECK CONSTRAINT [CK_StockBalances_Quantity_NonNegative]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [CK_TransactionLines_BaseQuantity_Positive] CHECK  (([BaseQuantity]>(0)))
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [CK_TransactionLines_BaseQuantity_Positive]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [CK_TransactionLines_ConversionFactor_Positive] CHECK  (([ConversionFactor]>(0)))
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [CK_TransactionLines_ConversionFactor_Positive]
GO
ALTER TABLE [dbo].[TransactionLines]  WITH CHECK ADD  CONSTRAINT [CK_TransactionLines_Quantity_Positive] CHECK  (([Quantity]>(0)))
GO
ALTER TABLE [dbo].[TransactionLines] CHECK CONSTRAINT [CK_TransactionLines_Quantity_Positive]
GO
ALTER TABLE [dbo].[TransactionNumberCounters]  WITH CHECK ADD  CONSTRAINT [CK_TransactionNumberCounters_TransType] CHECK  (([TransType]=N'TRANSFER' OR [TransType]=N'OUT' OR [TransType]=N'IN'))
GO
ALTER TABLE [dbo].[TransactionNumberCounters] CHECK CONSTRAINT [CK_TransactionNumberCounters_TransType]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [CK_Transactions_StoreRules] CHECK  (([TransType]=N'IN' AND [FromStoreId] IS NULL AND [ToStoreId] IS NOT NULL OR [TransType]=N'OUT' AND [FromStoreId] IS NOT NULL AND [ToStoreId] IS NULL OR [TransType]=N'TRANSFER' AND [FromStoreId] IS NOT NULL AND [ToStoreId] IS NOT NULL AND [FromStoreId]<>[ToStoreId]))
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [CK_Transactions_StoreRules]
GO
ALTER TABLE [dbo].[Transactions]  WITH CHECK ADD  CONSTRAINT [CK_Transactions_TransType] CHECK  (([TransType]=N'TRANSFER' OR [TransType]=N'OUT' OR [TransType]=N'IN'))
GO
ALTER TABLE [dbo].[Transactions] CHECK CONSTRAINT [CK_Transactions_TransType]
GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_AddAudit]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_AddAudit]
(
    @InventoryId INT,
    @ActionType NVARCHAR(50),
    @ActionDescription NVARCHAR(1000),
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.AnnualInventoryAudit
    (
        InventoryId,
        ActionType,
        ActionDescription,
        PerformedBy,
        PerformedAt
    )
    VALUES
    (
        @InventoryId,
        @ActionType,
        @ActionDescription,
        @UserId,
        GETDATE()
    );
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_ApproveAndClose]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_ApproveAndClose]
(
    @InventoryId INT,
    @UserId INT,
    @CloseNotes NVARCHAR(500) = NULL
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        DECLARE
            @StoreId INT,
            @InventoryYear INT,
            @InventoryNo NVARCHAR(50),
            @Status NVARCHAR(20),
            @TransDate DATE,
            @InTransId INT,
            @OutTransId INT,
            @InTransNo NVARCHAR(50),
            @OutTransNo NVARCHAR(50),
            @CloseAuditDescription NVARCHAR(1000),
            @AuditLogDescription NVARCHAR(1000);

        SELECT
            @StoreId = StoreId,
            @InventoryYear = InventoryYear,
            @InventoryNo = InventoryNo,
            @Status = Status,
            @TransDate = InventoryDate
        FROM dbo.AnnualInventorySessions WITH (UPDLOCK)
        WHERE InventoryId = @InventoryId;

        IF @StoreId IS NULL
        BEGIN
            RAISERROR(N'الجرد غير موجود.', 16, 1);
            RETURN;
        END;

        IF @Status IN (N'CLOSED', N'CANCELLED')
        BEGIN
            RAISERROR(N'لا يمكن اعتماد جرد مغلق أو ملغى.', 16, 1);
            RETURN;
        END;

        IF EXISTS
        (
            SELECT 1
            FROM dbo.AnnualInventoryLines
            WHERE InventoryId = @InventoryId
              AND CountedQuantity IS NULL
        )
        BEGIN
            RAISERROR(N'لا يمكن اعتماد الجرد قبل إدخال كل الكميات الفعلية.', 16, 1);
            RETURN;
        END;

        IF NOT EXISTS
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

        BEGIN TRANSACTION;

        UPDATE L
        SET
            ApprovalSystemQuantity = ISNULL(SB.Quantity, 0),
            AdjustmentQuantity = L.CountedQuantity - ISNULL(SB.Quantity, 0)
        FROM dbo.AnnualInventoryLines L
        LEFT JOIN dbo.StockBalances SB
            ON SB.StoreId = @StoreId
           AND SB.ItemId = L.ItemId
        WHERE L.InventoryId = @InventoryId;

        SET @InTransNo =
            N'AI-IN-' +
            CAST(@InventoryId AS NVARCHAR(20)) +
            N'-' +
            REPLACE(REPLACE(REPLACE(CONVERT(NVARCHAR(19), GETDATE(), 120), N'-', N''), N':', N''), N' ', N'');

        SET @OutTransNo =
            N'AI-OUT-' +
            CAST(@InventoryId AS NVARCHAR(20)) +
            N'-' +
            REPLACE(REPLACE(REPLACE(CONVERT(NVARCHAR(19), DATEADD(SECOND, 1, GETDATE()), 120), N'-', N''), N':', N''), N' ', N'');

        IF EXISTS
        (
            SELECT 1
            FROM dbo.AnnualInventoryLines
            WHERE InventoryId = @InventoryId
              AND AdjustmentQuantity > 0
        )
        BEGIN
            INSERT INTO dbo.Transactions
            (
                TransNo,
                TransType,
                FromStoreId,
                ToStoreId,
                TransDate,
                OrderedBy,
                Notes,
                CreatedBy,
                CreatedAt
            )
            VALUES
            (
                @InTransNo,
                N'IN',
                NULL,
                @StoreId,
                @TransDate,
                N'الجرد السنوي',
                N'تسوية زيادة من الجرد السنوي رقم: ' + ISNULL(@InventoryNo, N''),
                @UserId,
                GETDATE()
            );

            SET @InTransId = CONVERT(INT, SCOPE_IDENTITY());

            INSERT INTO dbo.TransactionLines
            (
                TransId,
                ItemId,
                UnitId,
                Quantity,
                ConversionFactor,
                BaseQuantity
            )
            SELECT
                @InTransId,
                L.ItemId,
                L.UnitId,
                L.AdjustmentQuantity,
                1,
                L.AdjustmentQuantity
            FROM dbo.AnnualInventoryLines L
            WHERE L.InventoryId = @InventoryId
              AND L.AdjustmentQuantity > 0;

            MERGE dbo.StockBalances AS Target
            USING
            (
                SELECT
                    ItemId,
                    SUM(AdjustmentQuantity) AS Quantity
                FROM dbo.AnnualInventoryLines
                WHERE InventoryId = @InventoryId
                  AND AdjustmentQuantity > 0
                GROUP BY ItemId
            ) AS Source
            ON Target.StoreId = @StoreId
           AND Target.ItemId = Source.ItemId
            WHEN MATCHED THEN
                UPDATE SET Target.Quantity = Target.Quantity + Source.Quantity
            WHEN NOT MATCHED THEN
                INSERT (StoreId, ItemId, Quantity)
                VALUES (@StoreId, Source.ItemId, Source.Quantity);
        END;

        IF EXISTS
        (
            SELECT 1
            FROM dbo.AnnualInventoryLines
            WHERE InventoryId = @InventoryId
              AND AdjustmentQuantity < 0
        )
        BEGIN
            INSERT INTO dbo.Transactions
            (
                TransNo,
                TransType,
                FromStoreId,
                ToStoreId,
                TransDate,
                OrderedBy,
                Notes,
                CreatedBy,
                CreatedAt
            )
            VALUES
            (
                @OutTransNo,
                N'OUT',
                @StoreId,
                NULL,
                @TransDate,
                N'الجرد السنوي',
                N'تسوية نقص من الجرد السنوي رقم: ' + ISNULL(@InventoryNo, N''),
                @UserId,
                GETDATE()
            );

            SET @OutTransId = CONVERT(INT, SCOPE_IDENTITY());

            INSERT INTO dbo.TransactionLines
            (
                TransId,
                ItemId,
                UnitId,
                Quantity,
                ConversionFactor,
                BaseQuantity
            )
            SELECT
                @OutTransId,
                L.ItemId,
                L.UnitId,
                ABS(L.AdjustmentQuantity),
                1,
                ABS(L.AdjustmentQuantity)
            FROM dbo.AnnualInventoryLines L
            WHERE L.InventoryId = @InventoryId
              AND L.AdjustmentQuantity < 0;

            UPDATE SB
            SET SB.Quantity = SB.Quantity - ABS(L.AdjustmentQuantity)
            FROM dbo.StockBalances SB
            INNER JOIN dbo.AnnualInventoryLines L
                ON L.ItemId = SB.ItemId
            WHERE L.InventoryId = @InventoryId
              AND L.AdjustmentQuantity < 0
              AND SB.StoreId = @StoreId;
        END;

        UPDATE dbo.AnnualInventorySessions
        SET
            Status = N'CLOSED',
            ApprovedBy = @UserId,
            ApprovedAt = GETDATE(),
            ClosedBy = @UserId,
            ClosedAt = GETDATE(),
            AdjustmentInTransId = @InTransId,
            AdjustmentOutTransId = @OutTransId,
            Notes =
                CASE
                    WHEN @CloseNotes IS NULL OR LTRIM(RTRIM(@CloseNotes)) = N'' THEN Notes
                    ELSE ISNULL(Notes, N'') + N' | إغلاق: ' + @CloseNotes
                END
        WHERE InventoryId = @InventoryId;

        SET @CloseAuditDescription = N'اعتماد وإغلاق الجرد السنوي وإنشاء تسويات المخزون.';

        EXEC dbo.usp_AnnualInventory_AddAudit
            @InventoryId = @InventoryId,
            @ActionType = N'CLOSE',
            @ActionDescription = @CloseAuditDescription,
            @UserId = @UserId;

        IF OBJECT_ID(N'dbo.AuditLog', N'U') IS NOT NULL
        BEGIN
            SET @AuditLogDescription = N'اعتماد وإغلاق الجرد السنوي رقم: ' + ISNULL(@InventoryNo, N'');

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
                N'AnnualInventory',
                @InventoryId,
                N'CLOSE',
                @AuditLogDescription,
                @UserId
            );
        END;

        COMMIT TRANSACTION;

        SELECT
            @InventoryId AS InventoryId,
            @InTransId AS AdjustmentInTransId,
            @OutTransId AS AdjustmentOutTransId;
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
            RAISERROR(N'لا يمكن إغلاق الجرد لأن التسوية ستؤدي إلى رصيد سالب. راجع الكميات الفعلية.', 16, 1);
            RETURN;
        END;

        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);
    END CATCH
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_Cancel]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_Cancel]
(
    @InventoryId INT,
    @CancelReason NVARCHAR(500),
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @CancelReason IS NULL OR LTRIM(RTRIM(@CancelReason)) = N''
    BEGIN
        RAISERROR(N'سبب الإلغاء مطلوب.', 16, 1);
        RETURN;
    END;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.AnnualInventorySessions
        WHERE InventoryId = @InventoryId
          AND Status = N'CLOSED'
    )
    BEGIN
        RAISERROR(N'لا يمكن إلغاء جرد مغلق.', 16, 1);
        RETURN;
    END;

    UPDATE dbo.AnnualInventorySessions
    SET
        Status = N'CANCELLED',
        CancelledBy = @UserId,
        CancelledAt = GETDATE(),
        CancelReason = @CancelReason
    WHERE InventoryId = @InventoryId
      AND Status <> N'CLOSED';

    DECLARE @CancelAuditDescription NVARCHAR(1000);

    SET @CancelAuditDescription = N'إلغاء الجرد. السبب: ' + ISNULL(@CancelReason, N'');

    EXEC dbo.usp_AnnualInventory_AddAudit
        @InventoryId = @InventoryId,
        @ActionType = N'CANCEL',
        @ActionDescription = @CancelAuditDescription,
        @UserId = @UserId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_Create]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_Create]
(
    @InventoryId INT OUTPUT,
    @InventoryYear INT,
    @StoreId INT,
    @InventoryDate DATE,
    @Notes NVARCHAR(MAX) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF @InventoryYear IS NULL OR @InventoryYear < 2000 OR @InventoryYear > 2100
        BEGIN
            RAISERROR(N'سنة الجرد غير صحيحة.', 16, 1);
            RETURN;
        END;

        IF @StoreId IS NULL OR @StoreId <= 0
        BEGIN
            RAISERROR(N'يجب تحديد المخزن.', 16, 1);
            RETURN;
        END;

        IF @InventoryDate IS NULL
            SET @InventoryDate = CONVERT(DATE, GETDATE());

        IF NOT EXISTS
        (
            SELECT 1
            FROM dbo.Stores
            WHERE StoreId = @StoreId
              AND IsActive = 1
        )
        BEGIN
            RAISERROR(N'المخزن غير موجود أو غير نشط.', 16, 1);
            RETURN;
        END;

        IF EXISTS
        (
            SELECT 1
            FROM dbo.Stores
            WHERE ParentStoreId = @StoreId
              AND IsActive = 1
        )
        BEGIN
            RAISERROR(N'لا يمكن فتح جرد على مخزن رئيسي له مخازن فرعية. اختر مخزناً تشغيلياً نهائياً.', 16, 1);
            RETURN;
        END;

        IF NOT EXISTS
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

        IF EXISTS
        (
            SELECT 1
            FROM dbo.AnnualInventorySessions
            WHERE InventoryYear = @InventoryYear
              AND StoreId = @StoreId
              AND Status <> N'CANCELLED'
        )
        BEGIN
            RAISERROR(N'يوجد جرد سنوي سابق لنفس السنة والمخزن.', 16, 1);
            RETURN;
        END;

        BEGIN TRANSACTION;

        DECLARE @NextNo INT;
        DECLARE @InventoryNo NVARCHAR(50);
        DECLARE @CreateAuditDescription NVARCHAR(1000);

        SELECT
            @NextNo = ISNULL(MAX(InventoryId), 0) + 1
        FROM dbo.AnnualInventorySessions WITH (TABLOCKX, HOLDLOCK);

        SET @InventoryNo =
            N'AI-' +
            CAST(@InventoryYear AS NVARCHAR(4)) +
            N'-' +
            RIGHT(N'000000' + CAST(@NextNo AS NVARCHAR(20)), 6);

        INSERT INTO dbo.AnnualInventorySessions
        (
            InventoryNo,
            InventoryYear,
            StoreId,
            InventoryDate,
            Status,
            Notes,
            CreatedBy,
            CreatedAt
        )
        VALUES
        (
            @InventoryNo,
            @InventoryYear,
            @StoreId,
            @InventoryDate,
            N'DRAFT',
            @Notes,
            @UserId,
            GETDATE()
        );

        SET @InventoryId = CONVERT(INT, SCOPE_IDENTITY());

        INSERT INTO dbo.AnnualInventoryLines
        (
            InventoryId,
            ItemId,
            UnitId,
            SystemQuantity,
            CountedQuantity,
            DifferenceQuantity,
            LineStatus
        )
        SELECT
            @InventoryId,
            I.ItemId,
            I.UnitId,
            ISNULL(SB.Quantity, 0),
            NULL,
            NULL,
            N'NOT_COUNTED'
        FROM dbo.Items I
        LEFT JOIN dbo.StockBalances SB
            ON SB.ItemId = I.ItemId
           AND SB.StoreId = @StoreId
        WHERE I.IsActive = 1
        ORDER BY I.ItemName;

        SET @CreateAuditDescription = N'فتح جرد سنوي رقم: ' + ISNULL(@InventoryNo, N'');

        EXEC dbo.usp_AnnualInventory_AddAudit
            @InventoryId = @InventoryId,
            @ActionType = N'CREATE',
            @ActionDescription = @CreateAuditDescription,
            @UserId = @UserId;

        COMMIT TRANSACTION;

        SELECT
            @InventoryId AS InventoryId,
            @InventoryNo AS InventoryNo;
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

        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);
    END CATCH
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_GetLines]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_GetLines]
(
    @InventoryId INT,
    @OnlyDifferences BIT = 0,
    @SearchText NVARCHAR(200) = NULL
)
AS
BEGIN
    SET NOCOUNT ON;

    SET @SearchText = LTRIM(RTRIM(ISNULL(@SearchText, N'')));

    SELECT
        L.InventoryLineId,
        L.InventoryId,
        L.ItemId,
        I.ItemCode,
        I.ItemName,
        L.UnitId,
        U.UnitName,
        ISNULL(CP.CategoryPath, N'') AS CategoryPath,
        L.SystemQuantity,
        L.CountedQuantity,
        L.DifferenceQuantity,
        L.ApprovalSystemQuantity,
        L.AdjustmentQuantity,
        L.LineStatus,
        CASE L.LineStatus
            WHEN N'NOT_COUNTED' THEN N'غير مجرود'
            WHEN N'MATCH' THEN N'مطابق'
            WHEN N'EXCESS' THEN N'زيادة'
            WHEN N'SHORT' THEN N'نقص'
            ELSE L.LineStatus
        END AS LineStatusText,
        L.Notes,
        L.CountedBy,
        CU.FullName AS CountedByName,
        L.CountedAt,
        L.UpdatedBy,
        UU.FullName AS UpdatedByName,
        L.UpdatedAt
    FROM dbo.AnnualInventoryLines L
    INNER JOIN dbo.Items I ON I.ItemId = L.ItemId
    INNER JOIN dbo.Units U ON U.UnitId = L.UnitId
    LEFT JOIN dbo.vw_ItemCategoryPaths CP ON CP.CategoryId = I.CategoryId
    LEFT JOIN dbo.Users CU ON CU.UserId = L.CountedBy
    LEFT JOIN dbo.Users UU ON UU.UserId = L.UpdatedBy
    WHERE L.InventoryId = @InventoryId
      AND
      (
          @OnlyDifferences = 0
          OR ISNULL(L.DifferenceQuantity, 0) <> 0
      )
      AND
      (
          @SearchText = N''
          OR I.ItemCode LIKE N'%' + @SearchText + N'%'
          OR I.ItemName LIKE N'%' + @SearchText + N'%'
      )
    ORDER BY
        I.ItemName,
        I.ItemCode;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_GetSessions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_GetSessions]
(
    @InventoryYear INT = NULL,
    @StoreId INT = NULL,
    @Status NVARCHAR(20) = NULL
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        S.InventoryId,
        S.InventoryNo,
        S.InventoryYear,
        S.StoreId,
        ISNULL(SP.StorePath, ST.StoreName) AS StorePath,
        S.InventoryDate,
        S.Status,
        CASE S.Status
            WHEN N'DRAFT' THEN N'مسودة'
            WHEN N'COUNTING' THEN N'جاري الجرد'
            WHEN N'REVIEW' THEN N'تحت المراجعة'
            WHEN N'CLOSED' THEN N'مغلق'
            WHEN N'CANCELLED' THEN N'ملغى'
            ELSE S.Status
        END AS StatusText,
        S.Notes,
        S.CreatedBy,
        U.FullName AS CreatedByName,
        S.CreatedAt,
        S.ApprovedAt,
        S.ClosedAt,
        S.AdjustmentInTransId,
        S.AdjustmentOutTransId,
        COUNT(L.InventoryLineId) AS LinesCount,
        SUM(CASE WHEN L.CountedQuantity IS NOT NULL THEN 1 ELSE 0 END) AS CountedLines,
        SUM(CASE WHEN L.LineStatus = N'MATCH' THEN 1 ELSE 0 END) AS MatchLines,
        SUM(CASE WHEN L.LineStatus = N'EXCESS' THEN 1 ELSE 0 END) AS ExcessLines,
        SUM(CASE WHEN L.LineStatus = N'SHORT' THEN 1 ELSE 0 END) AS ShortLines
    FROM dbo.AnnualInventorySessions S
    INNER JOIN dbo.Stores ST ON ST.StoreId = S.StoreId
    LEFT JOIN dbo.vw_StorePaths SP ON SP.StoreId = S.StoreId
    LEFT JOIN dbo.Users U ON U.UserId = S.CreatedBy
    LEFT JOIN dbo.AnnualInventoryLines L ON L.InventoryId = S.InventoryId
    WHERE (@InventoryYear IS NULL OR @InventoryYear <= 0 OR S.InventoryYear = @InventoryYear)
      AND (@StoreId IS NULL OR @StoreId <= 0 OR S.StoreId = @StoreId)
      AND (@Status IS NULL OR @Status = N'' OR @Status = N'ALL' OR S.Status = @Status)
    GROUP BY
        S.InventoryId,
        S.InventoryNo,
        S.InventoryYear,
        S.StoreId,
        ISNULL(SP.StorePath, ST.StoreName),
        S.InventoryDate,
        S.Status,
        S.Notes,
        S.CreatedBy,
        U.FullName,
        S.CreatedAt,
        S.ApprovedAt,
        S.ClosedAt,
        S.AdjustmentInTransId,
        S.AdjustmentOutTransId
    ORDER BY
        S.InventoryYear DESC,
        S.CreatedAt DESC,
        S.InventoryId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_GetSummary]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_GetSummary]
(
    @InventoryId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        S.InventoryId,
        S.InventoryNo,
        S.InventoryYear,
        S.InventoryDate,
        S.Status,
        CASE S.Status
            WHEN N'DRAFT' THEN N'مسودة'
            WHEN N'COUNTING' THEN N'جاري الجرد'
            WHEN N'REVIEW' THEN N'تحت المراجعة'
            WHEN N'CLOSED' THEN N'مغلق'
            WHEN N'CANCELLED' THEN N'ملغى'
            ELSE S.Status
        END AS StatusText,
        S.StoreId,
        ISNULL(SP.StorePath, ST.StoreName) AS StorePath,

        COUNT(L.InventoryLineId) AS LinesCount,
        SUM(CASE WHEN L.CountedQuantity IS NOT NULL THEN 1 ELSE 0 END) AS CountedLines,
        SUM(CASE WHEN L.LineStatus = N'NOT_COUNTED' THEN 1 ELSE 0 END) AS NotCountedLines,
        SUM(CASE WHEN L.LineStatus = N'MATCH' THEN 1 ELSE 0 END) AS MatchLines,
        SUM(CASE WHEN L.LineStatus = N'EXCESS' THEN 1 ELSE 0 END) AS ExcessLines,
        SUM(CASE WHEN L.LineStatus = N'SHORT' THEN 1 ELSE 0 END) AS ShortLines,

        SUM(ISNULL(L.SystemQuantity, 0)) AS TotalSystemQuantity,
        SUM(ISNULL(L.CountedQuantity, 0)) AS TotalCountedQuantity,
        SUM(ISNULL(L.DifferenceQuantity, 0)) AS TotalDifferenceQuantity,
        SUM(ISNULL(L.AdjustmentQuantity, 0)) AS TotalAdjustmentQuantity,

        S.AdjustmentInTransId,
        S.AdjustmentOutTransId
    FROM dbo.AnnualInventorySessions S
    INNER JOIN dbo.Stores ST ON ST.StoreId = S.StoreId
    LEFT JOIN dbo.vw_StorePaths SP ON SP.StoreId = S.StoreId
    LEFT JOIN dbo.AnnualInventoryLines L ON L.InventoryId = S.InventoryId
    WHERE S.InventoryId = @InventoryId
    GROUP BY
        S.InventoryId,
        S.InventoryNo,
        S.InventoryYear,
        S.InventoryDate,
        S.Status,
        S.StoreId,
        ISNULL(SP.StorePath, ST.StoreName),
        S.AdjustmentInTransId,
        S.AdjustmentOutTransId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_SaveLine]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_SaveLine]
(
    @InventoryLineId INT,
    @CountedQuantity DECIMAL(18,3),
    @Notes NVARCHAR(500) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF @InventoryLineId IS NULL OR @InventoryLineId <= 0
        BEGIN
            RAISERROR(N'سطر الجرد غير محدد.', 16, 1);
            RETURN;
        END;

        IF @CountedQuantity IS NULL OR @CountedQuantity < 0
        BEGIN
            RAISERROR(N'الكمية الفعلية يجب أن تكون أكبر أو تساوي صفر.', 16, 1);
            RETURN;
        END;

        IF NOT EXISTS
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

        DECLARE
            @InventoryId INT,
            @Status NVARCHAR(20),
            @SystemQuantity DECIMAL(18,3),
            @Difference DECIMAL(18,3),
            @LineStatus NVARCHAR(20);

        SELECT
            @InventoryId = L.InventoryId,
            @SystemQuantity = L.SystemQuantity,
            @Status = S.Status
        FROM dbo.AnnualInventoryLines L
        INNER JOIN dbo.AnnualInventorySessions S ON S.InventoryId = L.InventoryId
        WHERE L.InventoryLineId = @InventoryLineId;

        IF @InventoryId IS NULL
        BEGIN
            RAISERROR(N'سطر الجرد غير موجود.', 16, 1);
            RETURN;
        END;

        IF @Status IN (N'CLOSED', N'CANCELLED')
        BEGIN
            RAISERROR(N'لا يمكن تعديل جرد مغلق أو ملغى.', 16, 1);
            RETURN;
        END;

        SET @Difference = @CountedQuantity - @SystemQuantity;

        SET @LineStatus =
            CASE
                WHEN @Difference = 0 THEN N'MATCH'
                WHEN @Difference > 0 THEN N'EXCESS'
                ELSE N'SHORT'
            END;

        BEGIN TRANSACTION;

        UPDATE dbo.AnnualInventoryLines
        SET
            CountedQuantity = @CountedQuantity,
            DifferenceQuantity = @Difference,
            LineStatus = @LineStatus,
            Notes = @Notes,
            CountedBy = @UserId,
            CountedAt = CASE WHEN CountedAt IS NULL THEN GETDATE() ELSE CountedAt END,
            UpdatedBy = @UserId,
            UpdatedAt = GETDATE()
        WHERE InventoryLineId = @InventoryLineId;

        UPDATE dbo.AnnualInventorySessions
        SET
            Status = CASE WHEN Status = N'DRAFT' THEN N'COUNTING' ELSE Status END,
            StartedBy = CASE WHEN StartedBy IS NULL THEN @UserId ELSE StartedBy END,
            StartedAt = CASE WHEN StartedAt IS NULL THEN GETDATE() ELSE StartedAt END
        WHERE InventoryId = @InventoryId
          AND Status IN (N'DRAFT', N'COUNTING', N'REVIEW');

        EXEC dbo.usp_AnnualInventory_AddAudit
            @InventoryId = @InventoryId,
            @ActionType = N'SAVE_LINE',
            @ActionDescription = N'تعديل كمية فعلية في سطر جرد.',
            @UserId = @UserId;

        COMMIT TRANSACTION;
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

        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);
    END CATCH
END

GO
/****** Object:  StoredProcedure [dbo].[usp_AnnualInventory_SendToReview]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_AnnualInventory_SendToReview]
(
    @InventoryId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS
    (
        SELECT 1
        FROM dbo.AnnualInventorySessions
        WHERE InventoryId = @InventoryId
          AND Status IN (N'DRAFT', N'COUNTING')
    )
    BEGIN
        RAISERROR(N'الجرد غير موجود أو لا يمكن إرساله للمراجعة.', 16, 1);
        RETURN;
    END;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.AnnualInventoryLines
        WHERE InventoryId = @InventoryId
          AND CountedQuantity IS NULL
    )
    BEGIN
        RAISERROR(N'لا يمكن إرسال الجرد للمراجعة قبل إدخال كل الكميات الفعلية.', 16, 1);
        RETURN;
    END;

    UPDATE dbo.AnnualInventorySessions
    SET
        Status = N'REVIEW',
        ReviewedBy = @UserId,
        ReviewedAt = GETDATE()
    WHERE InventoryId = @InventoryId;

    EXEC dbo.usp_AnnualInventory_AddAudit
        @InventoryId = @InventoryId,
        @ActionType = N'REVIEW',
        @ActionDescription = N'إرسال الجرد للمراجعة.',
        @UserId = @UserId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_AddAudit]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_AddAudit]
(
    @DocumentId INT,
    @ActionType NVARCHAR(50),
    @ActionDescription NVARCHAR(1000),
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.ArchiveDocumentAudit(DocumentId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(@DocumentId, @ActionType, @ActionDescription, @UserId, GETDATE());

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveDocuments', @DocumentId, @ActionType, @ActionDescription, @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_AuditLog_Add]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_AuditLog_Add]
(
    @EntityName NVARCHAR(100),
    @EntityId INT,
    @ActionType NVARCHAR(50),
    @ActionDescription NVARCHAR(500),
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(@EntityName, @EntityId, @ActionType, @ActionDescription, @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_DashboardStats]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_DashboardStats]
(
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @UseAdvanced BIT;
    SET @UseAdvanced = CASE WHEN EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced) THEN 1 ELSE 0 END;

    SELECT
        COUNT(1) AS TotalDocuments,
        SUM(CASE WHEN D.ConfidentialityLevel >= 2 THEN 1 ELSE 0 END) AS SecretDocuments,
        SUM(CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN 0 ELSE 1 END) AS ProtectedDocuments,
        COUNT(DISTINCT D.FolderId) AS UsedFolders,
        SUM(CASE WHEN D.CreatedAt >= DATEADD(DAY, -30, GETDATE()) THEN 1 ELSE 0 END) AS DocumentsLast30Days
    FROM dbo.ArchiveDocuments D
    OUTER APPLY dbo.ufn_ArchiveFolderPermission_Effective(ISNULL(D.FolderId, -1), @UserId) EP
    WHERE D.IsDeleted = 0
      AND
      (
            @UseAdvanced = 0
            OR @CanViewSecret = 1
            OR ISNULL(EP.CanViewDocuments, 0) = 1
      )
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
      );
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_DeleteDocument]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_DeleteDocument]
(
    @DocumentId INT,
    @UserId INT,
    @CanDeleteSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF NOT EXISTS
    (
        SELECT 1
        FROM dbo.ArchiveDocuments D
        WHERE D.DocumentId = @DocumentId
          AND D.IsDeleted = 0
          AND
          (
                D.CreatedBy = @UserId
                OR D.OwnerUserId = @UserId
                OR @CanDeleteSecret = 1
                OR EXISTS
                (
                    SELECT 1
                    FROM dbo.ArchiveDocumentPermissions P
                    WHERE P.DocumentId = D.DocumentId
                      AND P.UserId = @UserId
                      AND P.CanDelete = 1
                )
          )
    )
    BEGIN
        RAISERROR(N'لا تملك صلاحية حذف هذه الوثيقة.', 16, 1);
        RETURN;
    END

    BEGIN TRANSACTION;

    UPDATE dbo.ArchiveDocuments
       SET IsDeleted = 1,
           DeletedBy = @UserId,
           DeletedAt = GETDATE()
     WHERE DocumentId = @DocumentId
       AND IsDeleted = 0;

    EXEC dbo.usp_Archive_AddAudit
        @DocumentId = @DocumentId,
        @ActionType = N'DELETE',
        @ActionDescription = N'حذف منطقي لوثيقة من الأرشيف',
        @UserId = @UserId;

    COMMIT TRANSACTION;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_DocumentOpened_Log]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_DocumentOpened_Log]
(
    @DocumentId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveDocuments', @DocumentId, N'OPEN_DOCUMENT', N'فتح وثيقة من الأرشيف الإلكتروني', @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_GetDocumentSecurity]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_GetDocumentSecurity]
(
    @DocumentId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT TOP 1
        DocumentId,
        CASE WHEN DocumentPasswordHash IS NULL OR DocumentPasswordHash = N'' THEN CAST(0 AS BIT) ELSE CAST(1 AS BIT) END AS HasPassword,
        DocumentPasswordHash,
        DocumentPasswordSalt
    FROM dbo.ArchiveDocuments
    WHERE DocumentId = @DocumentId
      AND IsDeleted = 0;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_GetFile]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_GetFile]
(
    @DocumentId INT,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @UseAdvanced BIT;
    DECLARE @FolderId INT;

    SET @UseAdvanced = CASE WHEN EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced) THEN 1 ELSE 0 END;

    SELECT @FolderId = FolderId
    FROM dbo.ArchiveDocuments
    WHERE DocumentId = @DocumentId
      AND IsDeleted = 0;

    IF @UseAdvanced = 1 AND @CanViewSecret = 0
    BEGIN
        IF NOT EXISTS
        (
            SELECT 1
            FROM dbo.ufn_ArchiveFolderPermission_Effective(ISNULL(@FolderId, -1), @UserId) EP
            WHERE EP.CanOpenFiles = 1
        )
        BEGIN
            RAISERROR(N'ليس لديك صلاحية فتح ملفات هذا المجلد.', 16, 1);
            RETURN;
        END
    END

    SELECT TOP 1
        F.FileId,
        F.DocumentId,
        F.FileName,
        F.FileExtension,
        F.FileData,
        F.FileSizeBytes
    FROM dbo.ArchiveDocumentFiles F
    INNER JOIN dbo.ArchiveDocuments D ON D.DocumentId = F.DocumentId
    WHERE F.DocumentId = @DocumentId
      AND D.IsDeleted = 0
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
      )
    ORDER BY F.IsPrimary DESC, F.FileId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_GrantPermission]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_GrantPermission]
(
    @DocumentId INT,
    @TargetUserId INT,
    @CanView BIT,
    @CanEdit BIT,
    @CanDelete BIT,
    @GrantedBy INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveDocuments WHERE DocumentId = @DocumentId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'الوثيقة غير موجودة.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE UserId = @TargetUserId AND IsActive = 1)
    BEGIN
        RAISERROR(N'المستخدم المطلوب غير موجود أو غير نشط.', 16, 1);
        RETURN;
    END

    IF EXISTS (SELECT 1 FROM dbo.ArchiveDocumentPermissions WHERE DocumentId = @DocumentId AND UserId = @TargetUserId)
    BEGIN
        UPDATE dbo.ArchiveDocumentPermissions
           SET CanView = @CanView,
               CanEdit = @CanEdit,
               CanDelete = @CanDelete,
               GrantedBy = @GrantedBy,
               GrantedAt = GETDATE()
         WHERE DocumentId = @DocumentId
           AND UserId = @TargetUserId;
    END
    ELSE
    BEGIN
        INSERT INTO dbo.ArchiveDocumentPermissions
        (
            DocumentId,
            UserId,
            CanView,
            CanEdit,
            CanDelete,
            GrantedBy,
            GrantedAt
        )
        VALUES
        (
            @DocumentId,
            @TargetUserId,
            @CanView,
            @CanEdit,
            @CanDelete,
            @GrantedBy,
            GETDATE()
        );
    END

    DECLARE @GrantAuditDescription NVARCHAR(1000);
    SET @GrantAuditDescription = N'منح صلاحية على وثيقة للمستخدم رقم: ' + CONVERT(NVARCHAR(20), @TargetUserId);

    EXEC dbo.usp_Archive_AddAudit
        @DocumentId = @DocumentId,
        @ActionType = N'GRANT',
        @ActionDescription = @GrantAuditDescription,
        @UserId = @GrantedBy;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_MoveDocumentToFolder]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_MoveDocumentToFolder]
(
    @DocumentId INT,
    @FolderId INT = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @FolderId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد غير موجود.', 16, 1);
        RETURN;
    END

    UPDATE dbo.ArchiveDocuments
       SET FolderId = @FolderId,
           UpdatedBy = @UserId,
           UpdatedAt = GETDATE()
     WHERE DocumentId = @DocumentId
       AND IsDeleted = 0;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveDocuments', @DocumentId, N'MOVE', N'نقل وثيقة إلى مجلد أرشيف', @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_NextDocumentNo]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_NextDocumentNo]
(
    @DocumentDate DATE,
    @DocumentNo NVARCHAR(50) OUTPUT
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Year INT;
    DECLARE @NextNumber INT;

    SET @Year = YEAR(@DocumentDate);

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveNumberCounters WITH (UPDLOCK, HOLDLOCK) WHERE DocumentYear = @Year)
    BEGIN
        INSERT INTO dbo.ArchiveNumberCounters(DocumentYear, LastNumber)
        VALUES(@Year, 0);
    END

    UPDATE dbo.ArchiveNumberCounters WITH (UPDLOCK, HOLDLOCK)
       SET LastNumber = LastNumber + 1
     WHERE DocumentYear = @Year;

    SELECT @NextNumber = LastNumber
      FROM dbo.ArchiveNumberCounters
     WHERE DocumentYear = @Year;

    SET @DocumentNo = N'DOC-' + CONVERT(NVARCHAR(4), @Year) + N'-' + RIGHT(N'000000' + CONVERT(NVARCHAR(20), @NextNumber), 6);
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportAuditLog]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportAuditLog]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @ActionType NVARCHAR(50) = NULL,
    @UserId INT = NULL
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        ROW_NUMBER() OVER (ORDER BY A.PerformedAt DESC, A.EntityName, A.EntityId DESC) AS RowNo,
        A.EntityName,
        A.EntityId,
        A.ActionType,
        A.ActionDescription,
        A.PerformedBy,
        U.FullName AS PerformedByName,
        A.PerformedAt
    FROM dbo.AuditLog A
    LEFT JOIN dbo.Users U ON U.UserId = A.PerformedBy
    WHERE
        (
            A.EntityName LIKE N'Archive%'
            OR A.EntityName IN
            (
                N'ArchiveDocuments',
                N'ArchiveFolders',
                N'ArchiveFolderPermissions',
                N'ArchiveDocumentPermissions'
            )
        )
      AND (@DateFrom IS NULL OR CONVERT(DATE, A.PerformedAt) >= @DateFrom)
      AND (@DateTo IS NULL OR CONVERT(DATE, A.PerformedAt) <= @DateTo)
      AND (@ActionType IS NULL OR @ActionType = N'' OR A.ActionType = @ActionType)
      AND (@UserId IS NULL OR @UserId <= 0 OR A.PerformedBy = @UserId)
    ORDER BY A.PerformedAt DESC, A.EntityName, A.EntityId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportDocuments]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportDocuments]
(
    @FolderId INT = NULL,
    @IncludeSubFolders BIT = 1,
    @SearchText NVARCHAR(200) = NULL,
    @DocumentType NVARCHAR(100) = NULL,
    @DocumentDirection TINYINT = NULL,
    @ConfidentialityLevel TINYINT = NULL,
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Q NVARCHAR(220);
    DECLARE @UseAdvanced BIT;

    SET @Q = NULL;
    SET @UseAdvanced = CASE WHEN OBJECT_ID(N'dbo.ArchiveFolderPermissionsAdvanced', N'U') IS NOT NULL
                             AND EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced)
                            THEN 1 ELSE 0 END;

    IF @SearchText IS NOT NULL AND LTRIM(RTRIM(@SearchText)) <> N''
        SET @Q = N'%' + LTRIM(RTRIM(@SearchText)) + N'%';

    ;WITH FolderScope AS
    (
        SELECT FolderId
        FROM dbo.ArchiveFolders
        WHERE FolderId = @FolderId
          AND IsDeleted = 0

        UNION ALL

        SELECT F.FolderId
        FROM dbo.ArchiveFolders F
        INNER JOIN FolderScope P ON P.FolderId = F.ParentFolderId
        WHERE F.IsDeleted = 0
          AND @IncludeSubFolders = 1
    )
    SELECT
        D.DocumentId,
        D.DocumentNo,
        D.DocumentType,
        D.DocumentDirection,
        CASE D.DocumentDirection
            WHEN 1 THEN N'وارد'
            WHEN 2 THEN N'صادر'
            ELSE N'داخلي'
        END AS DirectionText,
        D.ConfidentialityLevel,
        CASE D.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        D.FolderId,
        ISNULL(AF.FolderName, N'بدون مجلد') AS FolderName,
        ISNULL(AF.FolderPath, N'/بدون مجلد') AS FolderPath,
        D.ReferenceNo,
        D.DocumentDate,
        D.EntityName,
        D.Title,
        D.Notes,
        CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN CAST(0 AS BIT) ELSE CAST(1 AS BIT) END AS HasDocumentPassword,
        CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN N'' ELSE N'محمي' END AS ProtectedText,
        F.FileId,
        F.FileName,
        F.FileExtension,
        F.FileSizeBytes,
        D.OwnerUserId,
        D.CreatedBy,
        CU.FullName AS CreatedByName,
        D.CreatedAt
    FROM dbo.ArchiveDocuments D
    INNER JOIN dbo.Users CU ON CU.UserId = D.CreatedBy
    LEFT JOIN dbo.ArchiveFolders AF ON AF.FolderId = D.FolderId
    OUTER APPLY dbo.ufn_ArchiveFolderPermission_Effective(ISNULL(D.FolderId, -1), @UserId) EP
    OUTER APPLY
    (
        SELECT TOP 1
            FileId,
            FileName,
            FileExtension,
            FileSizeBytes
        FROM dbo.ArchiveDocumentFiles F
        WHERE F.DocumentId = D.DocumentId
        ORDER BY F.IsPrimary DESC, F.FileId DESC
    ) F
    WHERE D.IsDeleted = 0
      AND
      (
            @FolderId IS NULL
            OR
            (
                @IncludeSubFolders = 0
                AND D.FolderId = @FolderId
            )
            OR
            (
                @IncludeSubFolders = 1
                AND EXISTS (SELECT 1 FROM FolderScope FS WHERE FS.FolderId = D.FolderId)
            )
      )
      AND (@DocumentType IS NULL OR D.DocumentType = @DocumentType)
      AND (@DocumentDirection IS NULL OR D.DocumentDirection = @DocumentDirection)
      AND (@ConfidentialityLevel IS NULL OR D.ConfidentialityLevel = @ConfidentialityLevel)
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            @Q IS NULL
            OR D.DocumentNo LIKE @Q
            OR D.ReferenceNo LIKE @Q
            OR D.EntityName LIKE @Q
            OR D.Title LIKE @Q
            OR D.DocumentType LIKE @Q
            OR F.FileName LIKE @Q
            OR AF.FolderName LIKE @Q
            OR AF.FolderPath LIKE @Q
      )
      AND
      (
            @UseAdvanced = 0
            OR @CanViewSecret = 1
            OR ISNULL(EP.CanViewDocuments, 0) = 1
      )
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
      )
    ORDER BY D.DocumentDate DESC, D.DocumentId DESC
    OPTION (MAXRECURSION 100);
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportDocumentsByFolder]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportDocumentsByFolder]
(
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @UseAdvanced BIT;
    SET @UseAdvanced = CASE WHEN EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced) THEN 1 ELSE 0 END;

    SELECT
        ISNULL(F.FolderId, 0) AS FolderId,
        ISNULL(F.FolderName, N'بدون مجلد') AS FolderName,
        ISNULL(F.FolderPath, N'/بدون مجلد') AS FolderPath,
        COUNT(D.DocumentId) AS DocumentCount,
        SUM(CASE WHEN D.ConfidentialityLevel >= 2 THEN 1 ELSE 0 END) AS SecretCount,
        SUM(CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN 0 ELSE 1 END) AS ProtectedCount,
        MAX(D.CreatedAt) AS LastDocumentAt
    FROM dbo.ArchiveDocuments D
    LEFT JOIN dbo.ArchiveFolders F ON F.FolderId = D.FolderId
    OUTER APPLY dbo.ufn_ArchiveFolderPermission_Effective(ISNULL(D.FolderId, -1), @UserId) EP
    WHERE D.IsDeleted = 0
      AND
      (
            @UseAdvanced = 0
            OR @CanViewSecret = 1
            OR ISNULL(EP.CanViewDocuments, 0) = 1
      )
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
      )
    GROUP BY
        ISNULL(F.FolderId, 0),
        ISNULL(F.FolderName, N'بدون مجلد'),
        ISNULL(F.FolderPath, N'/بدون مجلد')
    ORDER BY DocumentCount DESC, FolderName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportFolderPermissions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportFolderPermissions]
(
    @FolderId INT = NULL
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        P.FolderPermissionId,
        F.FolderId,
        F.FolderName,
        F.FolderPath,
        P.PrincipalType,
        CASE WHEN P.PrincipalType = N'USER' THEN N'مستخدم' ELSE N'مجموعة' END AS PrincipalTypeText,
        P.PrincipalId,
        CASE WHEN P.PrincipalType = N'USER' THEN U.FullName ELSE G.GroupName END AS PrincipalName,
        P.PermissionMode,
        CASE WHEN P.PermissionMode = N'ALLOW' THEN N'سماح' ELSE N'منع' END AS PermissionModeText,
        P.ApplyToChildren,
        P.CanViewFolder,
        P.CanViewDocuments,
        P.CanOpenFiles,
        P.CanAddDocuments,
        P.CanEditDocuments,
        P.CanDeleteDocuments,
        P.CanPrintDocuments,
        P.CanGrantPermission,
        P.CanCreateSubFolders,
        T.TemplateName,
        P.Notes,
        P.CreatedAt
    FROM dbo.ArchiveFolderPermissionsAdvanced P
    INNER JOIN dbo.ArchiveFolders F ON F.FolderId = P.FolderId
    LEFT JOIN dbo.Users U ON P.PrincipalType = N'USER' AND U.UserId = P.PrincipalId
    LEFT JOIN dbo.ArchiveSecurityGroups G ON P.PrincipalType = N'GROUP' AND G.GroupId = P.PrincipalId
    LEFT JOIN dbo.ArchivePermissionTemplates T ON T.TemplateId = P.TemplateId
    WHERE (@FolderId IS NULL OR P.FolderId = @FolderId)
    ORDER BY F.FolderPath, P.PermissionMode, PrincipalTypeText, PrincipalName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportProtectedDocuments]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportProtectedDocuments]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        D.DocumentId,
        D.DocumentNo,
        D.DocumentDate,
        D.DocumentType,
        CASE D.DocumentDirection
            WHEN 1 THEN N'وارد'
            WHEN 2 THEN N'صادر'
            ELSE N'داخلي'
        END AS DirectionText,
        CASE D.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        D.ReferenceNo,
        D.EntityName,
        D.Title,
        ISNULL(F.FolderPath, N'-') AS FolderPath,
        U.FullName AS CreatedByName,
        D.CreatedAt
    FROM dbo.ArchiveDocuments D
    LEFT JOIN dbo.ArchiveFolders F ON F.FolderId = D.FolderId
    INNER JOIN dbo.Users U ON U.UserId = D.CreatedBy
    WHERE D.IsDeleted = 0
      AND D.DocumentPasswordHash IS NOT NULL
      AND D.DocumentPasswordHash <> N''
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    ORDER BY D.DocumentDate DESC, D.DocumentId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportSummaryByConfidentiality]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportSummaryByConfidentiality]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        D.ConfidentialityLevel,
        CASE D.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        COUNT(1) AS DocumentsCount,
        SUM(CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN 0 ELSE 1 END) AS ProtectedCount
    FROM dbo.ArchiveDocuments D
    WHERE D.IsDeleted = 0
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    GROUP BY D.ConfidentialityLevel
    ORDER BY D.ConfidentialityLevel;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportSummaryByDocumentType]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportSummaryByDocumentType]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        ISNULL(NULLIF(D.DocumentType, N''), N'غير محدد') AS DocumentType,
        COUNT(1) AS DocumentsCount,
        SUM(CASE WHEN D.DocumentDirection = 1 THEN 1 ELSE 0 END) AS IncomingCount,
        SUM(CASE WHEN D.DocumentDirection = 2 THEN 1 ELSE 0 END) AS OutgoingCount,
        SUM(CASE WHEN D.DocumentDirection = 0 THEN 1 ELSE 0 END) AS InternalCount,
        SUM(CASE WHEN D.ConfidentialityLevel >= 2 THEN 1 ELSE 0 END) AS SecretCount
    FROM dbo.ArchiveDocuments D
    WHERE D.IsDeleted = 0
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    GROUP BY ISNULL(NULLIF(D.DocumentType, N''), N'غير محدد')
    ORDER BY DocumentsCount DESC, DocumentType;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportSummaryByFolder]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportSummaryByFolder]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        ISNULL(F.FolderId, 0) AS FolderId,
        ISNULL(F.FolderName, N'بدون مجلد') AS FolderName,
        ISNULL(F.FolderPath, N'بدون مجلد') AS FolderPath,
        COUNT(1) AS DocumentsCount,
        SUM(CASE WHEN D.ConfidentialityLevel >= 2 THEN 1 ELSE 0 END) AS SecretCount,
        SUM(CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN 0 ELSE 1 END) AS ProtectedCount,
        MIN(D.DocumentDate) AS FirstDocumentDate,
        MAX(D.DocumentDate) AS LastDocumentDate
    FROM dbo.ArchiveDocuments D
    LEFT JOIN dbo.ArchiveFolders F ON F.FolderId = D.FolderId
    WHERE D.IsDeleted = 0
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    GROUP BY
        ISNULL(F.FolderId, 0),
        ISNULL(F.FolderName, N'بدون مجلد'),
        ISNULL(F.FolderPath, N'بدون مجلد')
    ORDER BY DocumentsCount DESC, FolderPath;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportSummaryByUser]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportSummaryByUser]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        U.UserId,
        U.Username,
        U.FullName,
        COUNT(1) AS DocumentsCount,
        SUM(CASE WHEN D.ConfidentialityLevel >= 2 THEN 1 ELSE 0 END) AS SecretCount,
        SUM(CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN 0 ELSE 1 END) AS ProtectedCount,
        MIN(D.CreatedAt) AS FirstCreatedAt,
        MAX(D.CreatedAt) AS LastCreatedAt
    FROM dbo.ArchiveDocuments D
    INNER JOIN dbo.Users U ON U.UserId = D.CreatedBy
    WHERE D.IsDeleted = 0
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    GROUP BY U.UserId, U.Username, U.FullName
    ORDER BY DocumentsCount DESC, U.FullName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_ReportUserActivity]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_ReportUserActivity]
(
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT = NULL,
    @ActionType NVARCHAR(50) = NULL
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        L.AuditId,
        L.EntityName,
        L.EntityId,
        L.ActionType,
        CASE L.ActionType
            WHEN N'OPEN_DOCUMENT' THEN N'فتح وثيقة'
            WHEN N'ALLOW_PERMISSION' THEN N'منح صلاحية'
            WHEN N'DENY_PERMISSION' THEN N'منع صلاحية'
            WHEN N'COPY_PERMISSIONS' THEN N'نسخ صلاحيات'
            WHEN N'MOVE' THEN N'نقل'
            WHEN N'CREATE' THEN N'إضافة'
            WHEN N'UPDATE' THEN N'تعديل'
            WHEN N'DELETE' THEN N'حذف'
            ELSE L.ActionType
        END AS ActionTypeText,
        L.ActionDescription,
        L.PerformedBy,
        U.FullName AS PerformedByName,
        L.PerformedAt
    FROM dbo.AuditLog L
    LEFT JOIN dbo.Users U ON U.UserId = L.PerformedBy
    WHERE
        (
            L.EntityName LIKE N'Archive%'
            OR L.ActionType IN (N'OPEN_DOCUMENT', N'ALLOW_PERMISSION', N'DENY_PERMISSION', N'COPY_PERMISSIONS')
        )
      AND (@DateFrom IS NULL OR CAST(L.PerformedAt AS DATE) >= @DateFrom)
      AND (@DateTo IS NULL OR CAST(L.PerformedAt AS DATE) <= @DateTo)
      AND (@UserId IS NULL OR L.PerformedBy = @UserId)
      AND (@ActionType IS NULL OR L.ActionType = @ActionType)
    ORDER BY L.PerformedAt DESC, L.AuditId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_SaveDocument]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_SaveDocument]
(
    @DocumentId INT = NULL,
    @DocumentType NVARCHAR(100),
    @DocumentDirection TINYINT,
    @ConfidentialityLevel TINYINT,
    @ReferenceNo NVARCHAR(100) = NULL,
    @DocumentDate DATE,
    @EntityName NVARCHAR(200) = NULL,
    @Title NVARCHAR(300),
    @Notes NVARCHAR(1000) = NULL,
    @FileName NVARCHAR(260) = NULL,
    @FileExtension NVARCHAR(20) = NULL,
    @FileData VARBINARY(MAX) = NULL,
    @FileSizeBytes BIGINT = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @DocumentType IS NULL OR LTRIM(RTRIM(@DocumentType)) = N''
    BEGIN
        RAISERROR(N'نوع الوثيقة مطلوب.', 16, 1);
        RETURN;
    END

    IF @Title IS NULL OR LTRIM(RTRIM(@Title)) = N''
    BEGIN
        RAISERROR(N'عنوان الوثيقة مطلوب.', 16, 1);
        RETURN;
    END

    IF @DocumentDirection NOT IN (0,1,2)
    BEGIN
        RAISERROR(N'اتجاه الوثيقة غير صحيح.', 16, 1);
        RETURN;
    END

    IF @ConfidentialityLevel NOT IN (0,1,2,3)
    BEGIN
        RAISERROR(N'درجة السرية غير صحيحة.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE UserId = @UserId AND IsActive = 1)
    BEGIN
        RAISERROR(N'المستخدم غير موجود أو غير نشط.', 16, 1);
        RETURN;
    END

    BEGIN TRANSACTION;

    IF @DocumentId IS NULL OR @DocumentId <= 0
    BEGIN
        IF @FileData IS NULL
        BEGIN
            RAISERROR(N'ملف الوثيقة مطلوب عند إنشاء وثيقة جديدة.', 16, 1);
            ROLLBACK TRANSACTION;
            RETURN;
        END

        DECLARE @DocumentNo NVARCHAR(50);

        EXEC dbo.usp_Archive_NextDocumentNo
            @DocumentDate = @DocumentDate,
            @DocumentNo = @DocumentNo OUTPUT;

        INSERT INTO dbo.ArchiveDocuments
        (
            DocumentNo,
            DocumentType,
            DocumentDirection,
            ConfidentialityLevel,
            ReferenceNo,
            DocumentDate,
            EntityName,
            Title,
            Notes,
            OwnerUserId,
            CreatedBy,
            CreatedAt,
            IsDeleted
        )
        VALUES
        (
            @DocumentNo,
            LTRIM(RTRIM(@DocumentType)),
            @DocumentDirection,
            @ConfidentialityLevel,
            NULLIF(LTRIM(RTRIM(@ReferenceNo)), N''),
            @DocumentDate,
            NULLIF(LTRIM(RTRIM(@EntityName)), N''),
            LTRIM(RTRIM(@Title)),
            NULLIF(LTRIM(RTRIM(@Notes)), N''),
            @UserId,
            @UserId,
            GETDATE(),
            0
        );

        SET @DocumentId = CONVERT(INT, SCOPE_IDENTITY());

        INSERT INTO dbo.ArchiveDocumentFiles
        (
            DocumentId,
            FileName,
            FileExtension,
            FileData,
            FileSizeBytes,
            IsPrimary,
            UploadedBy,
            UploadedAt
        )
        VALUES
        (
            @DocumentId,
            @FileName,
            @FileExtension,
            @FileData,
            @FileSizeBytes,
            1,
            @UserId,
            GETDATE()
        );

        DECLARE @CreateAuditDescription NVARCHAR(1000);
        SET @CreateAuditDescription = N'إضافة وثيقة إلى الأرشيف: ' + ISNULL(@DocumentNo, N'');

        EXEC dbo.usp_Archive_AddAudit
            @DocumentId = @DocumentId,
            @ActionType = N'CREATE',
            @ActionDescription = @CreateAuditDescription,
            @UserId = @UserId;
    END
    ELSE
    BEGIN
        IF NOT EXISTS
        (
            SELECT 1
            FROM dbo.ArchiveDocuments
            WHERE DocumentId = @DocumentId
              AND IsDeleted = 0
        )
        BEGIN
            RAISERROR(N'الوثيقة غير موجودة.', 16, 1);
            ROLLBACK TRANSACTION;
            RETURN;
        END

        UPDATE dbo.ArchiveDocuments
           SET DocumentType = LTRIM(RTRIM(@DocumentType)),
               DocumentDirection = @DocumentDirection,
               ConfidentialityLevel = @ConfidentialityLevel,
               ReferenceNo = NULLIF(LTRIM(RTRIM(@ReferenceNo)), N''),
               DocumentDate = @DocumentDate,
               EntityName = NULLIF(LTRIM(RTRIM(@EntityName)), N''),
               Title = LTRIM(RTRIM(@Title)),
               Notes = NULLIF(LTRIM(RTRIM(@Notes)), N''),
               UpdatedBy = @UserId,
               UpdatedAt = GETDATE()
         WHERE DocumentId = @DocumentId
           AND IsDeleted = 0;

        IF @FileData IS NOT NULL
        BEGIN
            UPDATE dbo.ArchiveDocumentFiles
               SET IsPrimary = 0
             WHERE DocumentId = @DocumentId;

            INSERT INTO dbo.ArchiveDocumentFiles
            (
                DocumentId,
                FileName,
                FileExtension,
                FileData,
                FileSizeBytes,
                IsPrimary,
                UploadedBy,
                UploadedAt
            )
            VALUES
            (
                @DocumentId,
                @FileName,
                @FileExtension,
                @FileData,
                @FileSizeBytes,
                1,
                @UserId,
                GETDATE()
            );
        END

        EXEC dbo.usp_Archive_AddAudit
            @DocumentId = @DocumentId,
            @ActionType = N'UPDATE',
            @ActionDescription = N'تعديل بيانات وثيقة في الأرشيف',
            @UserId = @UserId;
    END

    COMMIT TRANSACTION;

    SELECT
        D.DocumentId,
        D.DocumentNo
    FROM dbo.ArchiveDocuments D
    WHERE D.DocumentId = @DocumentId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_SearchDocuments]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_SearchDocuments]
(
    @SearchText NVARCHAR(200) = NULL,
    @DocumentType NVARCHAR(100) = NULL,
    @DocumentDirection TINYINT = NULL,
    @ConfidentialityLevel TINYINT = NULL,
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Q NVARCHAR(220);

    SET @Q = NULL;

    IF @SearchText IS NOT NULL AND LTRIM(RTRIM(@SearchText)) <> N''
        SET @Q = N'%' + LTRIM(RTRIM(@SearchText)) + N'%';

    SELECT
        D.DocumentId,
        D.DocumentNo,
        D.DocumentType,
        D.DocumentDirection,
        CASE D.DocumentDirection
            WHEN 1 THEN N'وارد'
            WHEN 2 THEN N'صادر'
            ELSE N'داخلي'
        END AS DirectionText,
        D.ConfidentialityLevel,
        CASE D.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        D.ReferenceNo,
        D.DocumentDate,
        D.EntityName,
        D.Title,
        D.Notes,
        F.FileId,
        F.FileName,
        F.FileExtension,
        F.FileSizeBytes,
        D.OwnerUserId,
        D.CreatedBy,
        CU.FullName AS CreatedByName,
        D.CreatedAt,
        D.UpdatedBy,
        D.UpdatedAt
    FROM dbo.ArchiveDocuments D
    INNER JOIN dbo.Users CU ON CU.UserId = D.CreatedBy
    OUTER APPLY
    (
        SELECT TOP 1
            FileId,
            FileName,
            FileExtension,
            FileSizeBytes
        FROM dbo.ArchiveDocumentFiles F
        WHERE F.DocumentId = D.DocumentId
        ORDER BY F.IsPrimary DESC, F.FileId DESC
    ) F
    WHERE D.IsDeleted = 0
      AND (@DocumentType IS NULL OR @DocumentType = N'' OR D.DocumentType = @DocumentType)
      AND (@DocumentDirection IS NULL OR D.DocumentDirection = @DocumentDirection)
      AND (@ConfidentialityLevel IS NULL OR D.ConfidentialityLevel = @ConfidentialityLevel)
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            @Q IS NULL
            OR D.DocumentNo LIKE @Q
            OR D.ReferenceNo LIKE @Q
            OR D.EntityName LIKE @Q
            OR D.Title LIKE @Q
            OR D.DocumentType LIKE @Q
            OR F.FileName LIKE @Q
      )
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    ORDER BY D.DocumentDate DESC, D.DocumentId DESC;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_SearchDocumentsByFolder]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_SearchDocumentsByFolder]
(
    @FolderId INT = NULL,
    @IncludeSubFolders BIT = 0,
    @SearchText NVARCHAR(200) = NULL,
    @DocumentDirection TINYINT = NULL,
    @ConfidentialityLevel TINYINT = NULL,
    @DateFrom DATE = NULL,
    @DateTo DATE = NULL,
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Q NVARCHAR(220);
    DECLARE @UseAdvanced BIT;

    SET @Q = NULL;
    SET @UseAdvanced = CASE WHEN EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced) THEN 1 ELSE 0 END;

    IF @SearchText IS NOT NULL AND LTRIM(RTRIM(@SearchText)) <> N''
        SET @Q = N'%' + LTRIM(RTRIM(@SearchText)) + N'%';

    ;WITH FolderScope AS
    (
        SELECT FolderId
        FROM dbo.ArchiveFolders
        WHERE FolderId = @FolderId
          AND IsDeleted = 0

        UNION ALL

        SELECT F.FolderId
        FROM dbo.ArchiveFolders F
        INNER JOIN FolderScope P ON P.FolderId = F.ParentFolderId
        WHERE F.IsDeleted = 0
          AND @IncludeSubFolders = 1
    )
    SELECT
        D.DocumentId,
        D.DocumentNo,
        D.DocumentType,
        D.DocumentDirection,
        CASE D.DocumentDirection
            WHEN 1 THEN N'وارد'
            WHEN 2 THEN N'صادر'
            ELSE N'داخلي'
        END AS DirectionText,
        D.ConfidentialityLevel,
        CASE D.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        D.FolderId,
        AF.FolderName,
        AF.FolderPath,
        D.ReferenceNo,
        D.DocumentDate,
        D.EntityName,
        D.Title,
        D.Notes,
        CASE WHEN D.DocumentPasswordHash IS NULL OR D.DocumentPasswordHash = N'' THEN CAST(0 AS BIT) ELSE CAST(1 AS BIT) END AS HasDocumentPassword,
        CAST(ISNULL(EP.CanViewDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanViewDocuments,
        CAST(ISNULL(EP.CanOpenFiles, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanOpenFiles,
        CAST(ISNULL(EP.CanEditDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanEditDocuments,
        CAST(ISNULL(EP.CanDeleteDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanDeleteDocuments,
        CAST(ISNULL(EP.CanPrintDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanPrintDocuments,
        F.FileId,
        F.FileName,
        F.FileExtension,
        F.FileSizeBytes,
        D.OwnerUserId,
        D.CreatedBy,
        CU.FullName AS CreatedByName,
        D.CreatedAt
    FROM dbo.ArchiveDocuments D
    INNER JOIN dbo.Users CU ON CU.UserId = D.CreatedBy
    LEFT JOIN dbo.ArchiveFolders AF ON AF.FolderId = D.FolderId
    OUTER APPLY dbo.ufn_ArchiveFolderPermission_Effective(ISNULL(D.FolderId, -1), @UserId) EP
    OUTER APPLY
    (
        SELECT TOP 1
            FileId,
            FileName,
            FileExtension,
            FileSizeBytes
        FROM dbo.ArchiveDocumentFiles F
        WHERE F.DocumentId = D.DocumentId
        ORDER BY F.IsPrimary DESC, F.FileId DESC
    ) F
    WHERE D.IsDeleted = 0
      AND
      (
            @FolderId IS NULL
            OR
            (
                @IncludeSubFolders = 0
                AND
                (
                    D.FolderId = @FolderId
                    OR (@FolderId IS NULL AND D.FolderId IS NULL)
                )
            )
            OR
            (
                @IncludeSubFolders = 1
                AND EXISTS (SELECT 1 FROM FolderScope FS WHERE FS.FolderId = D.FolderId)
            )
      )
      AND (@DocumentDirection IS NULL OR D.DocumentDirection = @DocumentDirection)
      AND (@ConfidentialityLevel IS NULL OR D.ConfidentialityLevel = @ConfidentialityLevel)
      AND (@DateFrom IS NULL OR D.DocumentDate >= @DateFrom)
      AND (@DateTo IS NULL OR D.DocumentDate <= @DateTo)
      AND
      (
            @Q IS NULL
            OR D.DocumentNo LIKE @Q
            OR D.ReferenceNo LIKE @Q
            OR D.EntityName LIKE @Q
            OR D.Title LIKE @Q
            OR D.DocumentType LIKE @Q
            OR F.FileName LIKE @Q
      )
      AND
      (
            @UseAdvanced = 0
            OR @CanViewSecret = 1
            OR ISNULL(EP.CanViewDocuments, 0) = 1
      )
      AND
      (
            D.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR D.CreatedBy = @UserId
            OR D.OwnerUserId = @UserId
            OR @UseAdvanced = 1
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveDocumentPermissions P
                WHERE P.DocumentId = D.DocumentId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    ORDER BY D.DocumentDate DESC, D.DocumentId DESC
    OPTION (MAXRECURSION 100);
END

GO
/****** Object:  StoredProcedure [dbo].[usp_Archive_SetDocumentPassword]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_Archive_SetDocumentPassword]
(
    @DocumentId INT,
    @PasswordHash NVARCHAR(256) = NULL,
    @PasswordSalt NVARCHAR(100) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @DocumentId IS NULL OR @DocumentId <= 0
    BEGIN
        RAISERROR(N'الوثيقة غير محددة.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveDocuments WHERE DocumentId = @DocumentId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'الوثيقة غير موجودة.', 16, 1);
        RETURN;
    END

    UPDATE dbo.ArchiveDocuments
       SET DocumentPasswordHash = NULLIF(@PasswordHash, N''),
           DocumentPasswordSalt = NULLIF(@PasswordSalt, N''),
           UpdatedBy = @UserId,
           UpdatedAt = GETDATE()
     WHERE DocumentId = @DocumentId
       AND IsDeleted = 0;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES
    (
        N'ArchiveDocuments',
        @DocumentId,
        N'PASSWORD',
        CASE WHEN NULLIF(@PasswordHash, N'') IS NULL THEN N'إزالة كلمة مرور وثيقة' ELSE N'تعيين/تعديل كلمة مرور وثيقة' END,
        @UserId,
        GETDATE()
    );
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_Delete]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_Delete]
(
    @FolderId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE ParentFolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'لا يمكن حذف المجلد لأنه يحتوي على مجلدات فرعية.', 16, 1);
        RETURN;
    END

    IF EXISTS (SELECT 1 FROM dbo.ArchiveDocuments WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'لا يمكن حذف المجلد لأنه يحتوي على وثائق.', 16, 1);
        RETURN;
    END

    UPDATE dbo.ArchiveFolders
       SET IsDeleted = 1,
           DeletedBy = @UserId,
           DeletedAt = GETDATE()
     WHERE FolderId = @FolderId
       AND IsDeleted = 0;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveFolders', @FolderId, N'DELETE', N'حذف منطقي لمجلد أرشيف', @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_GetPermissions]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_GetPermissions]
(
    @FolderId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @FolderId IS NULL OR @FolderId <= 0
    BEGIN
        RAISERROR(N'المجلد غير محدد.', 16, 1);
        RETURN;
    END

    SELECT
        P.FolderPermissionId,
        P.FolderId,
        P.UserId,
        U.Username,
        U.FullName,
        U.IsActive,
        CASE WHEN U.IsActive = 1 THEN N'نشط' ELSE N'موقوف' END AS StatusText,
        P.CanView,
        P.CanAdd,
        P.CanEdit,
        P.CanDelete,
        P.CanGrant AS CanPrint,
        P.CanGrant,
        P.GrantedBy,
        GU.FullName AS GrantedByName,
        P.GrantedAt
    FROM dbo.ArchiveFolderPermissions P
    INNER JOIN dbo.Users U ON U.UserId = P.UserId
    LEFT JOIN dbo.Users GU ON GU.UserId = P.GrantedBy
    WHERE P.FolderId = @FolderId
    ORDER BY U.FullName, U.Username;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_GetSecurity]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_GetSecurity]
(
    @FolderId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT TOP 1
        FolderId,
        CASE WHEN PasswordHash IS NULL OR PasswordHash = N'' THEN CAST(0 AS BIT) ELSE CAST(1 AS BIT) END AS HasPassword,
        PasswordHash,
        PasswordSalt
    FROM dbo.ArchiveFolders
    WHERE FolderId = @FolderId
      AND IsDeleted = 0;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_GetTree]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_GetTree]
(
    @UserId INT,
    @CanViewSecret BIT = 0
)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @UseAdvanced BIT;
    SET @UseAdvanced = CASE WHEN EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced) THEN 1 ELSE 0 END;

    SELECT
        F.FolderId,
        F.ParentFolderId,
        F.FolderName,
        ISNULL(F.FolderPath, N'/' + F.FolderName) AS FolderPath,
        F.ConfidentialityLevel,
        CASE F.ConfidentialityLevel
            WHEN 1 THEN N'داخلي'
            WHEN 2 THEN N'سري'
            WHEN 3 THEN N'سري جداً'
            ELSE N'عادي'
        END AS ConfidentialityText,
        CASE WHEN F.PasswordHash IS NULL OR F.PasswordHash = N'' THEN CAST(0 AS BIT) ELSE CAST(1 AS BIT) END AS HasPassword,
        CAST(ISNULL(EP.CanViewFolder, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanViewFolder,
        CAST(ISNULL(EP.CanViewDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanViewDocuments,
        CAST(ISNULL(EP.CanOpenFiles, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanOpenFiles,
        CAST(ISNULL(EP.CanAddDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanAddDocuments,
        CAST(ISNULL(EP.CanEditDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanEditDocuments,
        CAST(ISNULL(EP.CanDeleteDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanDeleteDocuments,
        CAST(ISNULL(EP.CanPrintDocuments, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanPrintDocuments,
        CAST(ISNULL(EP.CanGrantPermission, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanGrantPermission,
        CAST(ISNULL(EP.CanCreateSubFolders, CASE WHEN @UseAdvanced = 0 THEN 1 ELSE 0 END) AS BIT) AS CanCreateSubFolders,
        F.CreatedBy,
        F.CreatedAt
    FROM dbo.ArchiveFolders F
    OUTER APPLY dbo.ufn_ArchiveFolderPermission_Effective(F.FolderId, @UserId) EP
    WHERE F.IsDeleted = 0
      AND
      (
            @UseAdvanced = 0
            OR @CanViewSecret = 1
            OR ISNULL(EP.CanViewFolder, 0) = 1
      )
      AND
      (
            F.ConfidentialityLevel <= 1
            OR @CanViewSecret = 1
            OR F.CreatedBy = @UserId
            OR @UseAdvanced = 1
            OR EXISTS
            (
                SELECT 1
                FROM dbo.ArchiveFolderPermissions P
                WHERE P.FolderId = F.FolderId
                  AND P.UserId = @UserId
                  AND P.CanView = 1
            )
      )
    ORDER BY
        ISNULL(F.ParentFolderId, 0),
        F.FolderName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_GrantPermission]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_GrantPermission]
(
    @FolderId INT,
    @TargetUserId INT,
    @CanView BIT,
    @CanAdd BIT,
    @CanEdit BIT,
    @CanDelete BIT,
    @CanGrant BIT,
    @GrantedBy INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد غير موجود.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE UserId = @TargetUserId AND IsActive = 1)
    BEGIN
        RAISERROR(N'المستخدم المطلوب غير موجود أو غير نشط.', 16, 1);
        RETURN;
    END

    IF EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissions WHERE FolderId = @FolderId AND UserId = @TargetUserId)
    BEGIN
        UPDATE dbo.ArchiveFolderPermissions
           SET CanView = @CanView,
               CanAdd = @CanAdd,
               CanEdit = @CanEdit,
               CanDelete = @CanDelete,
               CanGrant = @CanGrant,
               GrantedBy = @GrantedBy,
               GrantedAt = GETDATE()
         WHERE FolderId = @FolderId
           AND UserId = @TargetUserId;
    END
    ELSE
    BEGIN
        INSERT INTO dbo.ArchiveFolderPermissions
        (
            FolderId,
            UserId,
            CanView,
            CanAdd,
            CanEdit,
            CanDelete,
            CanGrant,
            GrantedBy,
            GrantedAt
        )
        VALUES
        (
            @FolderId,
            @TargetUserId,
            @CanView,
            @CanAdd,
            @CanEdit,
            @CanDelete,
            @CanGrant,
            @GrantedBy,
            GETDATE()
        );
    END

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveFolderPermissions', @FolderId, N'GRANT', N'منح صلاحية مجلد للمستخدم رقم: ' + CONVERT(NVARCHAR(20), @TargetUserId), @GrantedBy, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_Move]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_Move]
(
    @FolderId INT,
    @NewParentFolderId INT = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @FolderId IS NULL OR @FolderId <= 0
    BEGIN
        RAISERROR(N'المجلد غير محدد.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد غير موجود.', 16, 1);
        RETURN;
    END

    IF @NewParentFolderId IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @NewParentFolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد الهدف غير موجود.', 16, 1);
        RETURN;
    END

    IF @FolderId = @NewParentFolderId
    BEGIN
        RAISERROR(N'لا يمكن نقل المجلد داخل نفسه.', 16, 1);
        RETURN;
    END

        DECLARE @IsMovingInsideChild BIT;
    SET @IsMovingInsideChild = 0;

    ;WITH Children AS
    (
        SELECT FolderId
        FROM dbo.ArchiveFolders
        WHERE ParentFolderId = @FolderId
          AND IsDeleted = 0

        UNION ALL

        SELECT F.FolderId
        FROM dbo.ArchiveFolders F
        INNER JOIN Children C ON C.FolderId = F.ParentFolderId
        WHERE F.IsDeleted = 0
    )
    SELECT @IsMovingInsideChild = 1
    FROM Children
    WHERE FolderId = @NewParentFolderId
    OPTION (MAXRECURSION 100);

    IF @IsMovingInsideChild = 1
    BEGIN
        RAISERROR(N'لا يمكن نقل المجلد داخل أحد مجلداته الفرعية.', 16, 1);
        RETURN;
    END

    BEGIN TRANSACTION;

    UPDATE dbo.ArchiveFolders
       SET ParentFolderId = @NewParentFolderId,
           UpdatedBy = @UserId,
           UpdatedAt = GETDATE()
     WHERE FolderId = @FolderId;

    /*
        إعادة بناء المسارات لكل الشجرة.
        هذا أبسط وآمن لأن عدد مجلدات الأرشيف عادة ليس ضخماً.
    */
    ;WITH Paths AS
    (
        SELECT
            FolderId,
            ParentFolderId,
            FolderName,
            CAST(N'/' + FolderName AS NVARCHAR(1000)) AS FolderPath
        FROM dbo.ArchiveFolders
        WHERE ParentFolderId IS NULL
          AND IsDeleted = 0

        UNION ALL

        SELECT
            C.FolderId,
            C.ParentFolderId,
            C.FolderName,
            CAST(P.FolderPath + N'/' + C.FolderName AS NVARCHAR(1000)) AS FolderPath
        FROM dbo.ArchiveFolders C
        INNER JOIN Paths P ON P.FolderId = C.ParentFolderId
        WHERE C.IsDeleted = 0
    )
    UPDATE F
       SET FolderPath = P.FolderPath
    FROM dbo.ArchiveFolders F
    INNER JOIN Paths P ON P.FolderId = F.FolderId
    OPTION (MAXRECURSION 100);

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveFolders', @FolderId, N'MOVE', N'نقل مجلد داخل شجرة الأرشيف', @UserId, GETDATE());

    COMMIT TRANSACTION;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_RevokePermission]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_RevokePermission]
(
    @FolderId INT,
    @TargetUserId INT,
    @RevokedBy INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @FolderId IS NULL OR @FolderId <= 0
    BEGIN
        RAISERROR(N'المجلد غير محدد.', 16, 1);
        RETURN;
    END

    IF @TargetUserId IS NULL OR @TargetUserId <= 0
    BEGIN
        RAISERROR(N'المستخدم غير محدد.', 16, 1);
        RETURN;
    END

    DELETE FROM dbo.ArchiveFolderPermissions
    WHERE FolderId = @FolderId
      AND UserId = @TargetUserId;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES
    (
        N'ArchiveFolderPermissions',
        @FolderId,
        N'REVOKE',
        N'إلغاء صلاحية مجلد عن المستخدم رقم: ' + CONVERT(NVARCHAR(20), @TargetUserId),
        @RevokedBy,
        GETDATE()
    );
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_Save]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_Save]
(
    @FolderId INT = NULL,
    @ParentFolderId INT = NULL,
    @FolderName NVARCHAR(200),
    @ConfidentialityLevel TINYINT,
    @PasswordHash NVARCHAR(256) = NULL,
    @PasswordSalt NVARCHAR(100) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    SET @FolderName = LTRIM(RTRIM(ISNULL(@FolderName, N'')));

    IF @FolderName = N''
    BEGIN
        RAISERROR(N'اسم المجلد مطلوب.', 16, 1);
        RETURN;
    END

    IF @ConfidentialityLevel NOT IN (0,1,2,3)
    BEGIN
        RAISERROR(N'درجة سرية المجلد غير صحيحة.', 16, 1);
        RETURN;
    END

    IF @ParentFolderId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @ParentFolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد الأب غير موجود.', 16, 1);
        RETURN;
    END

    BEGIN TRANSACTION;

    DECLARE @ParentPath NVARCHAR(1000);
    DECLARE @FolderPath NVARCHAR(1000);

    IF @ParentFolderId IS NULL
        SET @ParentPath = N'';
    ELSE
        SELECT @ParentPath = ISNULL(FolderPath, N'/' + FolderName)
        FROM dbo.ArchiveFolders
        WHERE FolderId = @ParentFolderId;

    SET @FolderPath = @ParentPath + N'/' + @FolderName;

    IF @FolderId IS NULL OR @FolderId <= 0
    BEGIN
        INSERT INTO dbo.ArchiveFolders
        (
            ParentFolderId,
            FolderName,
            FolderPath,
            ConfidentialityLevel,
            PasswordHash,
            PasswordSalt,
            CreatedBy,
            CreatedAt,
            IsDeleted
        )
        VALUES
        (
            @ParentFolderId,
            @FolderName,
            @FolderPath,
            @ConfidentialityLevel,
            NULLIF(@PasswordHash, N''),
            NULLIF(@PasswordSalt, N''),
            @UserId,
            GETDATE(),
            0
        );

        SET @FolderId = CONVERT(INT, SCOPE_IDENTITY());

        INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
        VALUES(N'ArchiveFolders', @FolderId, N'CREATE', N'إضافة مجلد أرشيف: ' + @FolderPath, @UserId, GETDATE());
    END
    ELSE
    BEGIN
        UPDATE dbo.ArchiveFolders
           SET ParentFolderId = @ParentFolderId,
               FolderName = @FolderName,
               FolderPath = @FolderPath,
               ConfidentialityLevel = @ConfidentialityLevel,
               PasswordHash = CASE WHEN @PasswordHash IS NULL THEN PasswordHash ELSE NULLIF(@PasswordHash, N'') END,
               PasswordSalt = CASE WHEN @PasswordSalt IS NULL THEN PasswordSalt ELSE NULLIF(@PasswordSalt, N'') END,
               UpdatedBy = @UserId,
               UpdatedAt = GETDATE()
         WHERE FolderId = @FolderId
           AND IsDeleted = 0;

        INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
        VALUES(N'ArchiveFolders', @FolderId, N'UPDATE', N'تعديل مجلد أرشيف: ' + @FolderPath, @UserId, GETDATE());
    END

    COMMIT TRANSACTION;

    SELECT
        FolderId,
        ParentFolderId,
        FolderName,
        FolderPath,
        ConfidentialityLevel
    FROM dbo.ArchiveFolders
    WHERE FolderId = @FolderId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolder_SetPassword]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolder_SetPassword]
(
    @FolderId INT,
    @PasswordHash NVARCHAR(256) = NULL,
    @PasswordSalt NVARCHAR(100) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF @FolderId IS NULL OR @FolderId <= 0
    BEGIN
        RAISERROR(N'المجلد غير محدد.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد غير موجود.', 16, 1);
        RETURN;
    END

    UPDATE dbo.ArchiveFolders
       SET PasswordHash = NULLIF(@PasswordHash, N''),
           PasswordSalt = NULLIF(@PasswordSalt, N''),
           UpdatedBy = @UserId,
           UpdatedAt = GETDATE()
     WHERE FolderId = @FolderId
       AND IsDeleted = 0;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES
    (
        N'ArchiveFolders',
        @FolderId,
        N'PASSWORD',
        CASE WHEN NULLIF(@PasswordHash, N'') IS NULL THEN N'إزالة كلمة مرور مجلد' ELSE N'تعيين/تعديل كلمة مرور مجلد' END,
        @UserId,
        GETDATE()
    );
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermission_Copy]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermission_Copy]
(
    @SourceFolderId INT,
    @TargetFolderId INT,
    @Overwrite BIT = 0,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @SourceFolderId IS NULL OR @SourceFolderId <= 0
    BEGIN
        RAISERROR(N'اختر المجلد المصدر.', 16, 1);
        RETURN;
    END

    IF @TargetFolderId IS NULL OR @TargetFolderId <= 0
    BEGIN
        RAISERROR(N'اختر المجلد الهدف.', 16, 1);
        RETURN;
    END

    IF @SourceFolderId = @TargetFolderId
    BEGIN
        RAISERROR(N'لا يمكن نسخ الصلاحيات إلى نفس المجلد.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @SourceFolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد المصدر غير موجود.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @TargetFolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد الهدف غير موجود.', 16, 1);
        RETURN;
    END

    BEGIN TRANSACTION;

    IF @Overwrite = 1
    BEGIN
        DELETE FROM dbo.ArchiveFolderPermissionsAdvanced
        WHERE FolderId = @TargetFolderId;
    END

    INSERT INTO dbo.ArchiveFolderPermissionsAdvanced
    (
        FolderId,
        PrincipalType,
        PrincipalId,
        PermissionMode,
        CanViewFolder,
        CanViewDocuments,
        CanOpenFiles,
        CanAddDocuments,
        CanEditDocuments,
        CanDeleteDocuments,
        CanPrintDocuments,
        CanGrantPermission,
        CanCreateSubFolders,
        ApplyToChildren,
        TemplateId,
        Notes,
        CreatedBy,
        CreatedAt
    )
    SELECT
        @TargetFolderId,
        S.PrincipalType,
        S.PrincipalId,
        S.PermissionMode,
        S.CanViewFolder,
        S.CanViewDocuments,
        S.CanOpenFiles,
        S.CanAddDocuments,
        S.CanEditDocuments,
        S.CanDeleteDocuments,
        S.CanPrintDocuments,
        S.CanGrantPermission,
        S.CanCreateSubFolders,
        S.ApplyToChildren,
        S.TemplateId,
        N'نسخت من مجلد رقم ' + CONVERT(NVARCHAR(20), @SourceFolderId),
        @UserId,
        GETDATE()
    FROM dbo.ArchiveFolderPermissionsAdvanced S
    WHERE S.FolderId = @SourceFolderId
      AND NOT EXISTS
      (
            SELECT 1
            FROM dbo.ArchiveFolderPermissionsAdvanced T
            WHERE T.FolderId = @TargetFolderId
              AND T.PrincipalType = S.PrincipalType
              AND T.PrincipalId = S.PrincipalId
              AND T.PermissionMode = S.PermissionMode
      );

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES
    (
        N'ArchiveFolderPermissionsAdvanced',
        @TargetFolderId,
        N'COPY_PERMISSIONS',
        N'نسخ صلاحيات مجلد من ' + CONVERT(NVARCHAR(20), @SourceFolderId) + N' إلى ' + CONVERT(NVARCHAR(20), @TargetFolderId),
        @UserId,
        GETDATE()
    );

    COMMIT TRANSACTION;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermission_GetEffective]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermission_GetEffective]
(
    @FolderId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolderPermissionsAdvanced)
    BEGIN
        SELECT
            @FolderId AS FolderId,
            @UserId AS UserId,
            CAST(1 AS BIT) AS CanViewFolder,
            CAST(1 AS BIT) AS CanViewDocuments,
            CAST(1 AS BIT) AS CanOpenFiles,
            CAST(1 AS BIT) AS CanAddDocuments,
            CAST(1 AS BIT) AS CanEditDocuments,
            CAST(1 AS BIT) AS CanDeleteDocuments,
            CAST(1 AS BIT) AS CanPrintDocuments,
            CAST(1 AS BIT) AS CanGrantPermission,
            CAST(1 AS BIT) AS CanCreateSubFolders;
        RETURN;
    END

    SELECT *
    FROM dbo.ufn_ArchiveFolderPermission_Effective(@FolderId, @UserId);
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermission_GetEffectiveDetails]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermission_GetEffectiveDetails]
(
    @FolderId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    ;WITH FolderParents AS
    (
        SELECT
            F.FolderId,
            F.ParentFolderId,
            F.FolderName,
            F.FolderPath,
            CAST(0 AS INT) AS Depth
        FROM dbo.ArchiveFolders F
        WHERE F.FolderId = @FolderId
          AND F.IsDeleted = 0

        UNION ALL

        SELECT
            P.FolderId,
            P.ParentFolderId,
            P.FolderName,
            P.FolderPath,
            FP.Depth + 1
        FROM dbo.ArchiveFolders P
        INNER JOIN FolderParents FP ON FP.ParentFolderId = P.FolderId
        WHERE P.IsDeleted = 0
    ),
    UserPrincipals AS
    (
        SELECT
            N'USER' AS PrincipalType,
            @UserId AS PrincipalId,
            U.FullName AS PrincipalName,
            N'مستخدم مباشر' AS PrincipalSource
        FROM dbo.Users U
        WHERE U.UserId = @UserId

        UNION ALL

        SELECT
            N'GROUP',
            GU.GroupId,
            G.GroupName,
            N'عضوية مجموعة'
        FROM dbo.ArchiveSecurityGroupUsers GU
        INNER JOIN dbo.ArchiveSecurityGroups G ON G.GroupId = GU.GroupId
        WHERE GU.UserId = @UserId
          AND G.IsActive = 1
    )
    SELECT
        P.FolderPermissionId,
        FP.FolderId,
        FP.FolderName,
        FP.FolderPath,
        FP.Depth,
        UP.PrincipalType,
        UP.PrincipalId,
        UP.PrincipalName,
        UP.PrincipalSource,
        P.PermissionMode,
        CASE WHEN P.PermissionMode = N'ALLOW' THEN N'سماح' ELSE N'منع' END AS PermissionModeText,
        P.ApplyToChildren,
        P.CanViewFolder,
        P.CanViewDocuments,
        P.CanOpenFiles,
        P.CanAddDocuments,
        P.CanEditDocuments,
        P.CanDeleteDocuments,
        P.CanPrintDocuments,
        P.CanGrantPermission,
        P.CanCreateSubFolders,
        P.Notes,
        P.CreatedAt
    FROM dbo.ArchiveFolderPermissionsAdvanced P
    INNER JOIN FolderParents FP ON FP.FolderId = P.FolderId
    INNER JOIN UserPrincipals UP
        ON UP.PrincipalType = P.PrincipalType
       AND UP.PrincipalId = P.PrincipalId
    WHERE P.FolderId = @FolderId
       OR P.ApplyToChildren = 1
    ORDER BY
        FP.Depth DESC,
        P.PermissionMode DESC,
        UP.PrincipalType,
        UP.PrincipalName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermissionAdvanced_Delete]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermissionAdvanced_Delete]
(
    @FolderPermissionId INT,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    DELETE FROM dbo.ArchiveFolderPermissionsAdvanced
    WHERE FolderPermissionId = @FolderPermissionId;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveFolderPermissionsAdvanced', @FolderPermissionId, N'DELETE', N'حذف صلاحية مجلد متقدمة', @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermissionAdvanced_GetByFolder]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermissionAdvanced_GetByFolder]
(
    @FolderId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        P.FolderPermissionId,
        P.FolderId,
        F.FolderName,
        F.FolderPath,
        P.PrincipalType,
        P.PrincipalId,
        CASE
            WHEN P.PrincipalType = N'USER' THEN U.FullName
            ELSE G.GroupName
        END AS PrincipalName,
        CASE
            WHEN P.PrincipalType = N'USER' THEN N'مستخدم'
            ELSE N'مجموعة'
        END AS PrincipalTypeText,
        P.PermissionMode,
        CASE WHEN P.PermissionMode = N'ALLOW' THEN N'سماح' ELSE N'منع' END AS PermissionModeText,
        P.CanViewFolder,
        P.CanViewDocuments,
        P.CanOpenFiles,
        P.CanAddDocuments,
        P.CanEditDocuments,
        P.CanDeleteDocuments,
        P.CanPrintDocuments,
        P.CanGrantPermission,
        P.CanCreateSubFolders,
        P.ApplyToChildren,
        T.TemplateName,
        P.Notes,
        P.CreatedAt
    FROM dbo.ArchiveFolderPermissionsAdvanced P
    INNER JOIN dbo.ArchiveFolders F ON F.FolderId = P.FolderId
    LEFT JOIN dbo.Users U ON P.PrincipalType = N'USER' AND U.UserId = P.PrincipalId
    LEFT JOIN dbo.ArchiveSecurityGroups G ON P.PrincipalType = N'GROUP' AND G.GroupId = P.PrincipalId
    LEFT JOIN dbo.ArchivePermissionTemplates T ON T.TemplateId = P.TemplateId
    WHERE P.FolderId = @FolderId
    ORDER BY P.PermissionMode, P.PrincipalType, PrincipalName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermissionAdvanced_MigrateFromOld]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermissionAdvanced_MigrateFromOld]
(
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.ArchiveFolderPermissionsAdvanced
    (
        FolderId,
        PrincipalType,
        PrincipalId,
        PermissionMode,
        CanViewFolder,
        CanViewDocuments,
        CanOpenFiles,
        CanAddDocuments,
        CanEditDocuments,
        CanDeleteDocuments,
        CanPrintDocuments,
        CanGrantPermission,
        ApplyToChildren,
        Notes,
        CreatedBy,
        CreatedAt
    )
    SELECT
        P.FolderId,
        N'USER',
        P.UserId,
        N'ALLOW',
        P.CanView,
        P.CanView,
        P.CanView,
        P.CanAdd,
        P.CanEdit,
        P.CanDelete,
        P.CanGrant,
        P.CanGrant,
        1,
        N'تم ترحيلها من جدول صلاحيات المجلدات القديم',
        @UserId,
        GETDATE()
    FROM dbo.ArchiveFolderPermissions P
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.ArchiveFolderPermissionsAdvanced A
        WHERE A.FolderId = P.FolderId
          AND A.PrincipalType = N'USER'
          AND A.PrincipalId = P.UserId
          AND A.PermissionMode = N'ALLOW'
    );

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveFolderPermissionsAdvanced', 0, N'MIGRATE', N'ترحيل صلاحيات المجلدات القديمة إلى النظام المتقدم', @UserId, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveFolderPermissionAdvanced_Save]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveFolderPermissionAdvanced_Save]
(
    @FolderPermissionId INT = NULL,
    @FolderId INT,
    @PrincipalType NVARCHAR(20),
    @PrincipalId INT,
    @PermissionMode NVARCHAR(20) = N'ALLOW',

    @CanViewFolder BIT,
    @CanViewDocuments BIT,
    @CanOpenFiles BIT,
    @CanAddDocuments BIT,
    @CanEditDocuments BIT,
    @CanDeleteDocuments BIT,
    @CanPrintDocuments BIT,
    @CanGrantPermission BIT,
    @CanCreateSubFolders BIT = 0,

    @ApplyToChildren BIT = 1,
    @TemplateId INT = NULL,
    @Notes NVARCHAR(500) = NULL,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SET @PrincipalType = UPPER(LTRIM(RTRIM(ISNULL(@PrincipalType, N''))));
    SET @PermissionMode = UPPER(LTRIM(RTRIM(ISNULL(@PermissionMode, N'ALLOW'))));

    IF @PrincipalType NOT IN (N'USER', N'GROUP')
    BEGIN
        RAISERROR(N'نوع المستفيد من الصلاحية غير صحيح.', 16, 1);
        RETURN;
    END

    IF @PermissionMode NOT IN (N'ALLOW', N'DENY')
    BEGIN
        RAISERROR(N'نوع الصلاحية يجب أن يكون ALLOW أو DENY.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveFolders WHERE FolderId = @FolderId AND IsDeleted = 0)
    BEGIN
        RAISERROR(N'المجلد غير موجود.', 16, 1);
        RETURN;
    END

    IF @PrincipalType = N'USER'
       AND NOT EXISTS (SELECT 1 FROM dbo.Users WHERE UserId = @PrincipalId)
    BEGIN
        RAISERROR(N'المستخدم غير موجود.', 16, 1);
        RETURN;
    END

    IF @PrincipalType = N'GROUP'
       AND NOT EXISTS (SELECT 1 FROM dbo.ArchiveSecurityGroups WHERE GroupId = @PrincipalId AND IsActive = 1)
    BEGIN
        RAISERROR(N'المجموعة غير موجودة أو موقوفة.', 16, 1);
        RETURN;
    END

    IF @FolderPermissionId IS NULL OR @FolderPermissionId <= 0
    BEGIN
        SELECT @FolderPermissionId = FolderPermissionId
        FROM dbo.ArchiveFolderPermissionsAdvanced
        WHERE FolderId = @FolderId
          AND PrincipalType = @PrincipalType
          AND PrincipalId = @PrincipalId
          AND PermissionMode = @PermissionMode;
    END

    IF @FolderPermissionId IS NULL OR @FolderPermissionId <= 0
    BEGIN
        INSERT INTO dbo.ArchiveFolderPermissionsAdvanced
        (
            FolderId, PrincipalType, PrincipalId, PermissionMode,
            CanViewFolder, CanViewDocuments, CanOpenFiles,
            CanAddDocuments, CanEditDocuments, CanDeleteDocuments,
            CanPrintDocuments, CanGrantPermission, CanCreateSubFolders,
            ApplyToChildren, TemplateId, Notes,
            CreatedBy, CreatedAt
        )
        VALUES
        (
            @FolderId, @PrincipalType, @PrincipalId, @PermissionMode,
            @CanViewFolder, @CanViewDocuments, @CanOpenFiles,
            @CanAddDocuments, @CanEditDocuments, @CanDeleteDocuments,
            @CanPrintDocuments, @CanGrantPermission, @CanCreateSubFolders,
            @ApplyToChildren, @TemplateId, NULLIF(@Notes, N''),
            @UserId, GETDATE()
        );

        SET @FolderPermissionId = CONVERT(INT, SCOPE_IDENTITY());
    END
    ELSE
    BEGIN
        UPDATE dbo.ArchiveFolderPermissionsAdvanced
           SET CanViewFolder = @CanViewFolder,
               CanViewDocuments = @CanViewDocuments,
               CanOpenFiles = @CanOpenFiles,
               CanAddDocuments = @CanAddDocuments,
               CanEditDocuments = @CanEditDocuments,
               CanDeleteDocuments = @CanDeleteDocuments,
               CanPrintDocuments = @CanPrintDocuments,
               CanGrantPermission = @CanGrantPermission,
               CanCreateSubFolders = @CanCreateSubFolders,
               ApplyToChildren = @ApplyToChildren,
               TemplateId = @TemplateId,
               Notes = NULLIF(@Notes, N''),
               UpdatedBy = @UserId,
               UpdatedAt = GETDATE()
         WHERE FolderPermissionId = @FolderPermissionId;
    END

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES
    (
        N'ArchiveFolderPermissionsAdvanced',
        @FolderPermissionId,
        CASE WHEN @PermissionMode = N'DENY' THEN N'DENY_PERMISSION' ELSE N'ALLOW_PERMISSION' END,
        N'حفظ صلاحية مجلد متقدمة',
        @UserId,
        GETDATE()
    );

    SELECT *
    FROM dbo.ArchiveFolderPermissionsAdvanced
    WHERE FolderPermissionId = @FolderPermissionId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchivePermissionTemplate_GetAll]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchivePermissionTemplate_GetAll]
AS
BEGIN
    SET NOCOUNT ON;

    SELECT *
    FROM dbo.ArchivePermissionTemplates
    WHERE IsActive = 1
    ORDER BY IsSystem DESC, TemplateName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveSecurityGroup_AddUser]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveSecurityGroup_AddUser]
(
    @GroupId INT,
    @TargetUserId INT,
    @AddedBy INT
)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM dbo.ArchiveSecurityGroups WHERE GroupId = @GroupId AND IsActive = 1)
    BEGIN
        RAISERROR(N'المجموعة غير موجودة أو موقوفة.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE UserId = @TargetUserId)
    BEGIN
        RAISERROR(N'المستخدم غير موجود.', 16, 1);
        RETURN;
    END

    IF NOT EXISTS
    (
        SELECT 1
        FROM dbo.ArchiveSecurityGroupUsers
        WHERE GroupId = @GroupId
          AND UserId = @TargetUserId
    )
    BEGIN
        INSERT INTO dbo.ArchiveSecurityGroupUsers(GroupId, UserId, AddedBy, AddedAt)
        VALUES(@GroupId, @TargetUserId, @AddedBy, GETDATE());

        INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
        VALUES(N'ArchiveSecurityGroupUsers', @GroupId, N'ADD_USER', N'إضافة مستخدم إلى مجموعة أرشيف: ' + CONVERT(NVARCHAR(20), @TargetUserId), @AddedBy, GETDATE());
    END
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveSecurityGroup_GetAll]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveSecurityGroup_GetAll]
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        GroupId,
        GroupName,
        Description,
        IsActive,
        CASE WHEN IsActive = 1 THEN N'نشطة' ELSE N'موقوفة' END AS StatusText,
        CreatedAt
    FROM dbo.ArchiveSecurityGroups
    ORDER BY GroupName;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveSecurityGroup_GetUsers]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveSecurityGroup_GetUsers]
(
    @GroupId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        GU.GroupUserId,
        GU.GroupId,
        GU.UserId,
        U.Username,
        U.FullName,
        U.IsActive,
        CASE WHEN U.IsActive = 1 THEN N'نشط' ELSE N'موقوف' END AS StatusText,
        GU.AddedAt,
        AU.FullName AS AddedByName
    FROM dbo.ArchiveSecurityGroupUsers GU
    INNER JOIN dbo.Users U ON U.UserId = GU.UserId
    LEFT JOIN dbo.Users AU ON AU.UserId = GU.AddedBy
    WHERE GU.GroupId = @GroupId
    ORDER BY U.FullName, U.Username;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveSecurityGroup_RemoveUser]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveSecurityGroup_RemoveUser]
(
    @GroupId INT,
    @TargetUserId INT,
    @RemovedBy INT
)
AS
BEGIN
    SET NOCOUNT ON;

    DELETE FROM dbo.ArchiveSecurityGroupUsers
    WHERE GroupId = @GroupId
      AND UserId = @TargetUserId;

    INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
    VALUES(N'ArchiveSecurityGroupUsers', @GroupId, N'REMOVE_USER', N'إزالة مستخدم من مجموعة أرشيف: ' + CONVERT(NVARCHAR(20), @TargetUserId), @RemovedBy, GETDATE());
END

GO
/****** Object:  StoredProcedure [dbo].[usp_ArchiveSecurityGroup_Save]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

CREATE PROCEDURE [dbo].[usp_ArchiveSecurityGroup_Save]
(
    @GroupId INT = NULL,
    @GroupName NVARCHAR(150),
    @Description NVARCHAR(500) = NULL,
    @IsActive BIT = 1,
    @UserId INT
)
AS
BEGIN
    SET NOCOUNT ON;

    SET @GroupName = LTRIM(RTRIM(ISNULL(@GroupName, N'')));

    IF @GroupName = N''
    BEGIN
        RAISERROR(N'اسم المجموعة مطلوب.', 16, 1);
        RETURN;
    END

    IF EXISTS
    (
        SELECT 1
        FROM dbo.ArchiveSecurityGroups
        WHERE GroupName = @GroupName
          AND GroupId <> ISNULL(@GroupId, 0)
    )
    BEGIN
        RAISERROR(N'اسم المجموعة موجود مسبقاً.', 16, 1);
        RETURN;
    END

    IF @GroupId IS NULL OR @GroupId <= 0
    BEGIN
        INSERT INTO dbo.ArchiveSecurityGroups(GroupName, Description, IsActive, CreatedBy, CreatedAt)
        VALUES(@GroupName, NULLIF(@Description, N''), @IsActive, @UserId, GETDATE());

        SET @GroupId = CONVERT(INT, SCOPE_IDENTITY());

        INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
        VALUES(N'ArchiveSecurityGroups', @GroupId, N'CREATE', N'إضافة مجموعة صلاحيات أرشيف: ' + @GroupName, @UserId, GETDATE());
    END
    ELSE
    BEGIN
        UPDATE dbo.ArchiveSecurityGroups
           SET GroupName = @GroupName,
               Description = NULLIF(@Description, N''),
               IsActive = @IsActive,
               UpdatedBy = @UserId,
               UpdatedAt = GETDATE()
         WHERE GroupId = @GroupId;

        INSERT INTO dbo.AuditLog(EntityName, EntityId, ActionType, ActionDescription, PerformedBy, PerformedAt)
        VALUES(N'ArchiveSecurityGroups', @GroupId, N'UPDATE', N'تعديل مجموعة صلاحيات أرشيف: ' + @GroupName, @UserId, GETDATE());
    END

    SELECT *
    FROM dbo.ArchiveSecurityGroups
    WHERE GroupId = @GroupId;
END

GO
/****** Object:  StoredProcedure [dbo].[usp_CancelInventoryTransaction]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_CancelInventoryTransaction]
(
    @TransId          INT,
    @CancelReason     NVARCHAR(500),
    @UserId           INT
)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY

        IF @TransId IS NULL OR @TransId <= 0
        BEGIN
            RAISERROR(N'رقم الحركة مطلوب.', 16, 1);
            RETURN;
        END;

        IF @CancelReason IS NULL OR LTRIM(RTRIM(@CancelReason)) = N''
        BEGIN
            RAISERROR(N'سبب الإلغاء مطلوب.', 16, 1);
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

        BEGIN TRANSACTION;

        DECLARE
            @TransType NVARCHAR(10),
            @FromStoreId INT,
            @ToStoreId INT,
            @IsCancelled BIT,
            @TransNo NVARCHAR(50);

        SELECT
            @TransType = TransType,
            @FromStoreId = FromStoreId,
            @ToStoreId = ToStoreId,
            @IsCancelled = IsCancelled,
            @TransNo = TransNo
        FROM dbo.Transactions WITH (UPDLOCK)
        WHERE TransId = @TransId;

        IF @TransType IS NULL
        BEGIN
            RAISERROR(N'الحركة غير موجودة.', 16, 1);
        END;

        IF @IsCancelled = 1
        BEGIN
            RAISERROR(N'هذه الحركة ملغاة مسبقاً.', 16, 1);
        END;

        DECLARE @GroupedLines TABLE
        (
            ItemId INT NOT NULL PRIMARY KEY,
            BaseQuantity DECIMAL(18,3) NOT NULL
        );

        INSERT INTO @GroupedLines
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

        /*
           Reverse transaction stock effect.
        */
        IF @TransType IN (N'OUT', N'TRANSFER')
        BEGIN
            UPDATE SB
            SET SB.Quantity = SB.Quantity + GL.BaseQuantity
            FROM dbo.StockBalances SB
            INNER JOIN @GroupedLines GL ON GL.ItemId = SB.ItemId
            WHERE SB.StoreId = @FromStoreId;
        END;

        IF @TransType IN (N'IN', N'TRANSFER')
        BEGIN
            UPDATE SB
            SET SB.Quantity = SB.Quantity - GL.BaseQuantity
            FROM dbo.StockBalances SB
            INNER JOIN @GroupedLines GL ON GL.ItemId = SB.ItemId
            WHERE SB.StoreId = @ToStoreId;
        END;

        UPDATE dbo.Transactions
        SET
            IsCancelled = 1,
            CancelledBy = @UserId,
            CancelledAt = GETDATE(),
            CancelReason = @CancelReason
        WHERE TransId = @TransId;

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
            N'CANCEL',
            N'إلغاء حركة مخزنية رقم: ' + ISNULL(@TransNo, N'') + N'. السبب: ' + @CancelReason,
            @UserId
        );

        COMMIT TRANSACTION;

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
            RAISERROR(N'لا يمكن إلغاء هذه الحركة لأن عكس أثرها سيؤدي إلى رصيد سالب.', 16, 1);
            RETURN;
        END;

        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);

    END CATCH;
END;
GO
/****** Object:  StoredProcedure [dbo].[usp_GetActiveReportHeaderSettings]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_GetActiveReportHeaderSettings]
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
/****** Object:  StoredProcedure [dbo].[usp_Report_ItemMovementCount]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_Report_ItemMovementCount]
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

    SELECT
        COUNT(1) + 1 AS TotalRows
    FROM dbo.TransactionLines TL
    INNER JOIN dbo.Transactions T ON T.TransId = TL.TransId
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
      );
END;
GO
/****** Object:  StoredProcedure [dbo].[usp_Report_ItemMovementWithOpeningBalance]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_Report_ItemMovementWithOpeningBalance]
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
/****** Object:  StoredProcedure [dbo].[usp_Report_ItemMovementWithOpeningBalancePaged]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_Report_ItemMovementWithOpeningBalancePaged]
(
    @ItemId      INT,
    @StoreId     INT = NULL,
    @DateFrom    DATE,
    @DateTo      DATE,
    @PageNumber  INT = 1,
    @PageSize    INT = 200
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

    IF @PageNumber IS NULL OR @PageNumber < 1
        SET @PageNumber = 1;

    IF @PageSize IS NULL OR @PageSize < 1
        SET @PageSize = 200;

    IF @PageSize > 1000
        SET @PageSize = 1000;

    DECLARE @Offset INT;
    SET @Offset = (@PageNumber - 1) * @PageSize;

    CREATE TABLE #Movement
    (
        RowNo INT IDENTITY(1,1) NOT NULL,
        TransId INT,
        LineId INT,
        TransNo NVARCHAR(50),
        TransTypeName NVARCHAR(50),
        TransType NVARCHAR(20),
        TransDate DATE,
        FromStoreId INT NULL,
        FromStorePath NVARCHAR(MAX),
        ToStoreId INT NULL,
        ToStorePath NVARCHAR(MAX),
        ItemId INT,
        ItemCode NVARCHAR(100),
        ItemName NVARCHAR(200),
        UnitId INT,
        UnitName NVARCHAR(100),
        Quantity DECIMAL(18,3),
        ConversionFactor DECIMAL(18,3),
        BaseQuantity DECIMAL(18,3),
        InQuantity DECIMAL(18,3),
        OutQuantity DECIMAL(18,3),
        RunningBalance DECIMAL(18,3),
        OrderedBy NVARCHAR(200),
        Notes NVARCHAR(MAX),
        IsCancelled BIT,
        IsOpeningRow BIT
    );

    INSERT INTO #Movement
    (
        TransId,
        LineId,
        TransNo,
        TransTypeName,
        TransType,
        TransDate,
        FromStoreId,
        FromStorePath,
        ToStoreId,
        ToStorePath,
        ItemId,
        ItemCode,
        ItemName,
        UnitId,
        UnitName,
        Quantity,
        ConversionFactor,
        BaseQuantity,
        InQuantity,
        OutQuantity,
        RunningBalance,
        OrderedBy,
        Notes,
        IsCancelled,
        IsOpeningRow
    )
    EXEC dbo.usp_Report_ItemMovementWithOpeningBalance
        @ItemId = @ItemId,
        @StoreId = @StoreId,
        @DateFrom = @DateFrom,
        @DateTo = @DateTo;

    SELECT
        TransId,
        LineId,
        TransNo,
        TransTypeName,
        TransType,
        TransDate,
        FromStoreId,
        FromStorePath,
        ToStoreId,
        ToStorePath,
        ItemId,
        ItemCode,
        ItemName,
        UnitId,
        UnitName,
        Quantity,
        ConversionFactor,
        BaseQuantity,
        InQuantity,
        OutQuantity,
        RunningBalance,
        OrderedBy,
        Notes,
        IsCancelled,
        IsOpeningRow
    FROM #Movement
    WHERE RowNo > @Offset
      AND RowNo <= (@Offset + @PageSize)
    ORDER BY RowNo;

    DROP TABLE #Movement;
END;
GO
/****** Object:  StoredProcedure [dbo].[usp_Report_TransactionsSummaryCount]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_Report_TransactionsSummaryCount]
(
    @DateFrom      DATE,
    @DateTo        DATE,
    @TransType     NVARCHAR(10) = N'ALL'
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

    SELECT COUNT(1) AS TotalRows
    FROM dbo.Transactions T
    WHERE T.TransDate >= @DateFrom
      AND T.TransDate <= @DateTo
      AND (@TransType = N'ALL' OR T.TransType = @TransType);
END;
GO
/****** Object:  StoredProcedure [dbo].[usp_Report_TransactionsSummaryPaged]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_Report_TransactionsSummaryPaged]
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
/****** Object:  StoredProcedure [dbo].[usp_SaveInventoryTransaction]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_SaveInventoryTransaction]
(
    @TransId             INT OUTPUT,
    @TransNo             NVARCHAR(50) = NULL,
    @TransType           NVARCHAR(10),
    @FromStoreId         INT = NULL,
    @ToStoreId           INT = NULL,
    @TransDate           DATE,
    @OrderedBy           NVARCHAR(200) = NULL,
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
/****** Object:  StoredProcedure [dbo].[usp_SaveReportHeaderSettings]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_SaveReportHeaderSettings]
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
/****** Object:  StoredProcedure [dbo].[usp_SaveUser]    Script Date: 05/12/2026 06:27:10 م ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE PROCEDURE [dbo].[usp_SaveUser]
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
USE [master]
GO
ALTER DATABASE [LocalInventoryDB] SET  READ_WRITE 
GO

/* ============================================================
   FINAL TRANSACTIONS EXTENSIONS PATCH
   Includes: Directors, Entities, Drivers, Sectors, Vehicles,
   transaction optional fields, views, reports, quick-add procs,
   and admin permissions.
   ============================================================ */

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
    @DateFrom DATE, @DateTo DATE, @TransType NVARCHAR(10)=N'ALL',
    @DirectorId INT=NULL, @DirectedEntityId INT=NULL, @DriverId INT=NULL, @SectorId INT=NULL, @VehicleId INT=NULL
)
AS
BEGIN
 SET NOCOUNT ON; SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL'))));
 SELECT COUNT(1) AS TotalRows
 FROM dbo.Transactions T
 WHERE T.TransDate>=@DateFrom AND T.TransDate<=@DateTo
   AND (@TransType=N'ALL' OR T.TransType=@TransType)
   AND (@DirectorId IS NULL OR @DirectorId<=0 OR T.DirectorId=@DirectorId)
   AND (@DirectedEntityId IS NULL OR @DirectedEntityId<=0 OR T.DirectedEntityId=@DirectedEntityId)
   AND (@DriverId IS NULL OR @DriverId<=0 OR T.DriverId=@DriverId)
   AND (@SectorId IS NULL OR @SectorId<=0 OR T.SectorId=@SectorId)
   AND (@VehicleId IS NULL OR @VehicleId<=0 OR T.VehicleId=@VehicleId);
END
GO
IF OBJECT_ID(N'dbo.usp_Report_TransactionsSummaryPaged', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_Report_TransactionsSummaryPaged;
GO
CREATE PROCEDURE dbo.usp_Report_TransactionsSummaryPaged
(
    @DateFrom DATE, @DateTo DATE, @TransType NVARCHAR(10)=N'ALL', @PageNumber INT=1, @PageSize INT=200,
    @DirectorId INT=NULL, @DirectedEntityId INT=NULL, @DriverId INT=NULL, @SectorId INT=NULL, @VehicleId INT=NULL
)
AS
BEGIN
 SET NOCOUNT ON; SET @TransType=UPPER(LTRIM(RTRIM(ISNULL(@TransType,N'ALL')))); IF @PageNumber<1 SET @PageNumber=1; IF @PageSize<1 SET @PageSize=200; IF @PageSize>1000 SET @PageSize=1000;
 DECLARE @Offset INT = (@PageNumber-1)*@PageSize;
 ;WITH SummaryData AS
 (
  SELECT V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate, ISNULL(V.FromStorePath,N'') AS FromStorePath, ISNULL(V.ToStorePath,N'') AS ToStorePath,
         V.DisplayDirectorName AS OrderedBy, V.DirectorName, V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo, V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter, V.NextMeter,
         CASE WHEN V.TransType=N'TRANSFER' THEN N'تحويل داخلي من: '+ISNULL(V.FromStorePath,N'')+N' إلى: '+ISNULL(V.ToStorePath,N'') ELSE V.Notes END AS Notes,
         V.IsCancelled, V.StatusText, COUNT(TL.LineId) AS LinesCount,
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
  GROUP BY V.TransId, V.TransNo, V.TransTypeName, V.TransType, V.TransDate, V.FromStorePath, V.ToStorePath, V.DisplayDirectorName, V.DirectorName, V.DirectedEntityName, V.DriverName, V.SectorName, V.VehicleUniqueNo, V.VehicleType, V.Model, V.Color, V.ManufactureYear, V.CurrentMeter, V.NextMeter, V.Notes, V.IsCancelled, V.StatusText
 )
 SELECT * FROM SummaryData ORDER BY TransDate DESC, TransId DESC OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY;
END
GO

DECLARE @AdminUserId INT;
SELECT @AdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
IF @AdminUserId IS NOT NULL
BEGIN
    INSERT INTO dbo.UserPermissions(UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    SELECT @AdminUserId, V.ScreenName, 1, 1, 1, 1, 1
    FROM (VALUES (N'TransactionLookups'),(N'TransactionDirectors'),(N'DirectedEntities'),(N'Drivers'),(N'Sectors'),(N'Vehicles')) V(ScreenName)
    WHERE NOT EXISTS (SELECT 1 FROM dbo.UserPermissions P WHERE P.UserId=@AdminUserId AND P.ScreenName=V.ScreenName);
END
GO
PRINT N'020_TransactionExtendedFields.sql completed successfully.';
GO

/* ============================================================
   Seed / update default admin user
   Username: admin
   Password: 123456
   Hash algorithm used by the C# project:
   Rfc2898DeriveBytes / PBKDF2-HMACSHA1, 10000 iterations, 32 bytes
   ============================================================ */
USE [LocalInventoryDB]
GO

DECLARE @AdminUserId INT;
DECLARE @PasswordSalt NVARCHAR(100) = N'ABEiM0RVZneImaq7zN3u/w==';
DECLARE @PasswordHash NVARCHAR(256) = N'mXzUZnnUMX8ifHcO2/nBHOPxNcq9K7PYu6I0AThukdM=';

IF EXISTS (SELECT 1 FROM dbo.Users WHERE Username = N'admin')
BEGIN
    UPDATE dbo.Users
    SET
        PasswordHash = @PasswordHash,
        PasswordSalt = @PasswordSalt,
        FullName = N'مدير النظام',
        IsActive = 1
    WHERE Username = N'admin';

    SELECT @AdminUserId = UserId
    FROM dbo.Users
    WHERE Username = N'admin';
END
ELSE
BEGIN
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
        N'admin',
        @PasswordHash,
        @PasswordSalt,
        N'مدير النظام',
        1,
        GETDATE()
    );

    SET @AdminUserId = SCOPE_IDENTITY();
END;

;WITH Screens AS
(
    SELECT ScreenName
    FROM (VALUES
        (N'Dashboard'),
        (N'Transactions'),
        (N'Stores'),
        (N'Categories'),
        (N'Items'),
        (N'Units'),
        (N'Users'),
        (N'Reports'),
        (N'AnnualInventory'),
        (N'Archive'),
        (N'ArchiveReports'),
        (N'ArchiveSecurityGroups'),
        (N'ArchiveSecret'),
        (N'BackupRestore'),
        (N'TransactionLookups'),
        (N'TransactionDirectors'),
        (N'DirectedEntities'),
        (N'Drivers'),
        (N'Sectors'),
        (N'Vehicles')
    ) AS V(ScreenName)
)
MERGE dbo.UserPermissions AS T
USING Screens AS S
ON T.UserId = @AdminUserId AND T.ScreenName = S.ScreenName
WHEN MATCHED THEN
    UPDATE SET
        CanView = 1,
        CanAdd = 1,
        CanEdit = 1,
        CanDelete = 1,
        CanPrint = 1
WHEN NOT MATCHED THEN
    INSERT (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    VALUES (@AdminUserId, S.ScreenName, 1, 1, 1, 1, 1);

SELECT
    UserId,
    Username,
    FullName,
    IsActive
FROM dbo.Users
WHERE UserId = @AdminUserId;
GO

PRINT N'Default admin user has been created or updated. Username=admin Password=123456';
GO


/* ============================================================
   FINAL PHASES 2-8 MIGRATIONS
   These sections are safe/re-runnable and complete the final DB.
   ============================================================ */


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

IF OBJECT_ID('dbo.usp_QuickAddVehicle','P') IS NOT NULL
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


/* ============================================================
   FINAL ADMIN USER + ALL PERMISSIONS
   Username: admin
   Password: 123456
   Ensures the administrator has all old and new permissions.
   ============================================================ */
USE [LocalInventoryDB]
GO

DECLARE @FinalAdminUserId INT;
DECLARE @FinalPasswordSalt NVARCHAR(100) = N'ABEiM0RVZneImaq7zN3u/w==';
DECLARE @FinalPasswordHash NVARCHAR(256) = N'mXzUZnnUMX8ifHcO2/nBHOPxNcq9K7PYu6I0AThukdM=';

IF EXISTS (SELECT 1 FROM dbo.Users WHERE Username = N'admin')
BEGIN
    UPDATE dbo.Users
    SET
        PasswordHash = @FinalPasswordHash,
        PasswordSalt = @FinalPasswordSalt,
        FullName = N'مدير النظام',
        IsActive = 1
    WHERE Username = N'admin';

    SELECT @FinalAdminUserId = UserId FROM dbo.Users WHERE Username = N'admin';
END
ELSE
BEGIN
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
        N'admin',
        @FinalPasswordHash,
        @FinalPasswordSalt,
        N'مدير النظام',
        1,
        GETDATE()
    );

    SET @FinalAdminUserId = SCOPE_IDENTITY();
END;

;WITH Screens AS
(
    SELECT V.ScreenName
    FROM (VALUES
        (N'Dashboard'),
        (N'Transactions'),
        (N'Stores'),
        (N'Categories'),
        (N'Items'),
        (N'Units'),
        (N'Users'),
        (N'Reports'),
        (N'TransactionReportsAdvanced'),
        (N'AnnualInventory'),
        (N'Archive'),
        (N'ArchiveReports'),
        (N'ArchiveSecurityGroups'),
        (N'ArchiveSecret'),
        (N'BackupRestore'),
        (N'TransactionLookups'),
        (N'TransactionLookupsMain'),
        (N'TransactionDirectors'),
        (N'DirectedEntities'),
        (N'Drivers'),
        (N'Sectors'),
        (N'Vehicles'),
        (N'AuditLog'),
        (N'OilChangeDueReport')
    ) AS V(ScreenName)
)
MERGE dbo.UserPermissions AS T
USING Screens AS S
ON T.UserId = @FinalAdminUserId AND T.ScreenName = S.ScreenName
WHEN MATCHED THEN
    UPDATE SET
        CanView = 1,
        CanAdd = 1,
        CanEdit = 1,
        CanDelete = 1,
        CanPrint = 1
WHEN NOT MATCHED THEN
    INSERT (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint)
    VALUES (@FinalAdminUserId, S.ScreenName, 1, 1, 1, 1, 1);

SELECT
    UserId,
    Username,
    FullName,
    IsActive
FROM dbo.Users
WHERE UserId = @FinalAdminUserId;
GO

PRINT N'FINAL FULL DATABASE SCRIPT completed. Admin user: admin / 123456';
GO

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

/* Dynamic report footer signatories */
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
CREATE PROCEDURE dbo.usp_GetReportFooterSignatories
AS
BEGIN
    SET NOCOUNT ON;
    SELECT SignatoryId, Title, PersonName, DisplayOrder, IsActive
    FROM dbo.ReportFooterSignatories
    WHERE IsActive = 1
    ORDER BY DisplayOrder, SignatoryId;
END
GO
IF OBJECT_ID(N'dbo.usp_ClearReportFooterSignatories', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_ClearReportFooterSignatories;
GO
CREATE PROCEDURE dbo.usp_ClearReportFooterSignatories
AS
BEGIN
    SET NOCOUNT ON;
    DELETE FROM dbo.ReportFooterSignatories;
END
GO
IF OBJECT_ID(N'dbo.usp_AddReportFooterSignatory', N'P') IS NOT NULL DROP PROCEDURE dbo.usp_AddReportFooterSignatory;
GO
CREATE PROCEDURE dbo.usp_AddReportFooterSignatory
    @Title NVARCHAR(100),
    @PersonName NVARCHAR(200) = NULL,
    @DisplayOrder INT
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO dbo.ReportFooterSignatories(Title, PersonName, DisplayOrder, IsActive)
    VALUES(NULLIF(LTRIM(RTRIM(@Title)), N''), NULLIF(LTRIM(RTRIM(ISNULL(@PersonName,N''))),N''), @DisplayOrder, 1);
END
GO
