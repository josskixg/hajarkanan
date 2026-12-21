"""Tests for manual IDX Stock Summary CSV/JSON importer."""

import json
from pathlib import Path

from hajarkanan_ml.sources.csv_import import import_idx_summary_path


def test_import_idx_csv_maps_columns_and_filters_warrants(tmp_path: Path) -> None:
    csv_file = tmp_path / "Ringkasan_Saham_20261218.csv"
    csv_file.write_text(
        "StockCode,StockName,OpenPrice,High,Low,Close,Volume,Value,Frequency,ForeignBuy,ForeignSell\n"
        "BBCA,Bank Central Asia,9500,9650,9475,9600,65000000,624000000000,18500,12000000,8000000\n"
        "BBCA-W,Waran BBCA,100,110,95,105,500000,52500000,200,0,0\n"
        "XPLQ,Reksa Dana ETF,500,505,498,502,100000,50200000,50,0,0\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    summary = import_idx_summary_path(csv_file, out_dir)
    assert summary["files_imported"] == 1
    assert summary["rows_imported"] == 1
    assert summary["symbols"] == 1
    assert summary["foreign_available_pct"] == 100.0
    assert summary["frequency_available_pct"] == 100.0

    import pandas as pd

    df = pd.read_parquet(out_dir / "idx_summary_merged.parquet")
    row = df.iloc[0]
    assert row["symbol"] == "BBCA"
    assert row["date"] == "2026-12-18"
    assert row["foreign_net"] == 4_000_000.0
    assert row["value_source"] == "idx_official"
    assert bool(row["foreign_available"]) is True
    assert bool(row["frequency_available"]) is True


def test_import_idx_json_envelope(tmp_path: Path) -> None:
    json_file = tmp_path / "summary.json"
    json_file.write_text(
        json.dumps(
            {
                "data": [
                    {
                        "StockCode": "BBRI",
                        "Date": "2026-12-18",
                        "OpenPrice": 4500,
                        "High": 4560,
                        "Low": 4480,
                        "Close": 4540,
                        "Volume": 100000000,
                        "Value": 454000000000,
                        "Frequency": 22000,
                        "ForeignBuy": 20000000,
                        "ForeignSell": 15000000,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_json"
    summary = import_idx_summary_path(json_file, out_dir)
    assert summary["rows_imported"] == 1
    assert summary["foreign_available_pct"] == 100.0
