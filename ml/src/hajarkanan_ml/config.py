"""Environment-driven portable configuration for hajarkanan-ml."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _repo_root_default() -> Path:
    # ml/src/hajarkanan_ml/config.py -> repo root is 4 levels up if run from checkout,
    # otherwise fall back to current working directory.
    here = Path(__file__).resolve()
    if len(here.parents) >= 4 and (here.parents[3] / "CONTRACTS.md").exists():
        return here.parents[3]
    return Path.cwd()


def _resolve_path(raw: str | None, base: Path, fallback: Path) -> Path:
    if not raw or not raw.strip():
        return fallback
    p = Path(raw.strip())
    if not p.is_absolute():
        p = base / p
    return p.resolve()


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    history_years: int = 6
    min_median_value_idr: float = 1_000_000_000.0
    liquidity_window_days: int = 20
    yahoo_delay_sec: float = 0.25
    idx_import_dir: Path | None = None
    symbols_file: Path | None = None
    snapshot_days: int = 5
    onnx_opset: int = 15

    @property
    def raw_eod_dir(self) -> Path:
        return self.data_dir / "raw" / "eod"

    @property
    def raw_yahoo_dir(self) -> Path:
        return self.raw_eod_dir / "yahoo"

    @property
    def raw_idx_dir(self) -> Path:
        return self.raw_eod_dir / "idx_imports"

    @property
    def raw_tv_daily_dir(self) -> Path:
        return self.raw_eod_dir / "tradingview_daily"

    @property
    def idx_summary_imports_dir(self) -> Path:
        if self.idx_import_dir is not None:
            return self.idx_import_dir
        return self.data_dir / "raw" / "idx_summary_imports"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "duckdb" / "hajarkanan.duckdb"

    @property
    def curated_dir(self) -> Path:
        return self.data_dir / "curated"

    @property
    def bars_parquet(self) -> Path:
        return self.curated_dir / "bars_daily.parquet"

    @property
    def universe_parquet(self) -> Path:
        return self.curated_dir / "universe_latest.parquet"

    @property
    def features_parquet(self) -> Path:
        return self.curated_dir / "features_daily.parquet"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "export"

    @property
    def stocks_export_dir(self) -> Path:
        return self.export_dir / "stocks"

    @property
    def feature_snapshot_json(self) -> Path:
        return self.export_dir / "feature_snapshot.json"

    @property
    def leaderboard_json(self) -> Path:
        return self.export_dir / "model_leaderboard.json"

    @property
    def pipeline_status_json(self) -> Path:
        return self.export_dir / "pipeline_status.json"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def active_manifest_json(self) -> Path:
        return self.models_dir / "active_manifest.json"

    def ensure_dirs(self) -> None:
        for path in (
            self.raw_yahoo_dir,
            self.raw_idx_dir,
            self.raw_tv_daily_dir,
            self.idx_summary_imports_dir,
            self.duckdb_path.parent,
            self.curated_dir,
            self.stocks_export_dir,
            self.models_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def load_settings(data_dir_override: str | Path | None = None) -> Settings:
    """Load settings from environment variables with portable defaults."""
    base = _repo_root_default()
    if data_dir_override is not None:
        raw_data = Path(data_dir_override)
        data_dir = (
            raw_data.resolve()
            if raw_data.is_absolute()
            else (Path.cwd() / raw_data).resolve()
        )
    else:
        data_dir = _resolve_path(os.getenv("DATA_DIR"), base, base / "data")

    idx_import_raw = os.getenv("ML_IDX_IMPORT_DIR")
    idx_import_dir = (
        _resolve_path(idx_import_raw, base, data_dir / "raw" / "idx_summary_imports")
        if idx_import_raw and idx_import_raw.strip()
        else data_dir / "raw" / "idx_summary_imports"
    )

    symbols_raw = os.getenv("ML_SYMBOLS_FILE")
    symbols_file = (
        _resolve_path(symbols_raw, base, base)
        if symbols_raw and symbols_raw.strip()
        else None
    )

    return Settings(
        data_dir=data_dir,
        history_years=max(1, int(os.getenv("ML_HISTORY_YEARS", "6"))),
        min_median_value_idr=float(os.getenv("ML_MIN_MEDIAN_VALUE_IDR", "1000000000")),
        liquidity_window_days=max(2, int(os.getenv("ML_LIQUIDITY_WINDOW_DAYS", "20"))),
        yahoo_delay_sec=max(0.0, float(os.getenv("ML_YAHOO_DELAY_SEC", "0.25"))),
        idx_import_dir=idx_import_dir,
        symbols_file=symbols_file,
        snapshot_days=max(1, int(os.getenv("ML_SNAPSHOT_DAYS", "5"))),
        onnx_opset=int(os.getenv("ML_ONNX_OPSET", "15")),
    )
