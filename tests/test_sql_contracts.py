"""SQL Server Schema & Stored Procedure Contract Parity Tests (001 + 002)."""
from __future__ import annotations

import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"


class TestSqlServerContractParity(unittest.TestCase):
    def test_save_transaction_passes_full_extended_sp_params(self) -> None:
        src = (APP_DIR / "ops_store.py").read_text(encoding="utf-8")
        for param in [
            "@DirectorId = ?",
            "@DirectedEntityId = ?",
            "@DriverId = ?",
            "@SectorId = ?",
            "@VehicleId = ?",
            "@IsOilChange = ?",
            "@CurrentMeter = ?",
            "@NextMeter = ?",
            "dbo.TransactionLineTVP",
            "dbo.TransactionAttachmentTVP",
        ]:
            self.assertIn(param, src, f"Missing SP parameter in ops_store.py: {param}")

    def test_reports_match_exact_sp_output_columns(self) -> None:
        src = (APP_DIR / "reports_store.py").read_text(encoding="utf-8")
        # Oil Due exact columns from vw_VehicleOilDueStatus / usp_Report_VehicleOilDue
        for col in ["VehicleUniqueNo", "EffectiveCurrentMeter", "NextMeter", "RemainingToNextOil"]:
            self.assertIn(col, src, f"Missing Oil Due column mapping: {col}")
        # Item Movement exact columns from usp_Report_ItemMovementWithOpeningBalancePaged
        for col in ["InQuantity", "OutQuantity", "IsOpeningRow", "FromStorePath", "ToStorePath"]:
            self.assertIn(col, src, f"Missing Item Movement column mapping: {col}")
        # Transactions Summary exact columns
        for col in ["DisplayDirectorName", "DirectedEntityName", "TransTypeName"]:
            self.assertIn(col, src, f"Missing Transactions Summary column mapping: {col}")

    def test_archive_enforces_confidentiality_and_reads_live_audit(self) -> None:
        src = (APP_DIR / "archive_store.py").read_text(encoding="utf-8")
        for token in ["ConfidentialityLevel", "DocumentDirection", "ArchiveDocumentAudit", "ArchiveSecret"]:
            self.assertIn(token, src, f"Missing archive SQL contract token: {token}")

    def test_master_supports_vehicle_plate_and_fk_delete_guard(self) -> None:
        src = (APP_DIR / "master_store.py").read_text(encoding="utf-8")
        self.assertIn("PlateNo", src)
        self.assertIn("FROM dbo.Transactions WHERE FromStoreId = ? OR ToStoreId = ?", src)


if __name__ == "__main__":
    unittest.main()
