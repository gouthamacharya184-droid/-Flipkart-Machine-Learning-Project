"""Shared pytest fixtures providing isolated temporary storage and database for backend tests."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import config, database
from app.main import app


@pytest.fixture(scope="session")
def test_client(tmp_path_factory):
    tmp_root = tmp_path_factory.mktemp("flipkart_test_env")
    storage_dir = tmp_root / "storage"
    db_path = tmp_root / "test.db"

    config.settings.STORAGE_DIR = str(storage_dir)
    config.settings.DATABASE_URL = f"sqlite:///{db_path.as_posix()}"
    config.settings.AUTO_INITIALIZE_DEFAULT_DATASET = False
    config.settings.ensure_storage_dirs()

    test_engine = create_engine(
        config.settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    database.engine = test_engine
    database.SessionLocal = TestingSessionLocal

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[database.get_db] = _override_get_db
    database.Base.metadata.create_all(bind=test_engine)

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    test_engine.dispose()


def build_realistic_support_csv(n_rows: int = 240, include_leakage_col: bool = False) -> bytes:
    """Create deterministic synthetic support interactions CSV strictly for automated tests."""
    rng = np.random.default_rng(42)
    channels = ["Inbound", "Outcall", "Email"]
    categories = ["Order Related", "Returns", "Product Quality", "Refunds", "Delivery"]
    subcats = ["Late Delivery", "Damaged Item", "Refund Pending", "Wrong Product", "Cancellation"]
    products = ["Electronics", "Fashion", "Home", "Mobile", "Appliances"]
    cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune"]
    agents = ["Agent_Alpha", "Agent_Beta", "Agent_Gamma", "Agent_Delta", "Agent_LowSample"]
    shifts = ["Morning", "Evening", "Night"]
    tenures = ["0-30", "31-90", ">90"]

    rows = []
    base_ts = pd.Timestamp("2025-01-01 09:00:00")
    for i in range(n_rows):
        ch = channels[i % len(channels)]
        cat = categories[i % len(categories)]
        sub = subcats[(i * 2) % len(subcats)]
        prod = products[(i * 3) % len(products)]
        city = cities[i % len(cities)]
        # Give Agent_LowSample only 5 rows to test sample-size reliability guard
        ag = "Agent_LowSample" if i < 5 else agents[i % 4]
        shift = shifts[i % len(shifts)]
        tenure = tenures[i % len(tenures)]

        ht = float(max(30, 180 + (i % 7) * 65 + rng.normal(0, 20)))
        price = float(round(299 + (i % 10) * 450, 2))

        # Construct non-random relationship so ML models learn genuine patterns
        if ch == "Inbound" and cat in ("Order Related", "Delivery") and ht < 360:
            csat = int(rng.choice([4, 5], p=[0.3, 0.7]))
            remark = "Quick resolution and very polite support, happy with service!"
        elif cat in ("Refunds", "Returns") and ht > 380:
            csat = int(rng.choice([1, 2], p=[0.6, 0.4]))
            remark = "Worst delayed refund experience, still unresolved and frustrated."
        else:
            csat = int(rng.choice([2, 3, 4, 5], p=[0.2, 0.25, 0.3, 0.25]))
            remark = "Okay support response, took moderate time."

        rep_at = base_ts + pd.Timedelta(hours=i * 2)
        resp_at = rep_at + pd.Timedelta(minutes=10 + (i % 45))
        survey_dt = rep_at + pd.Timedelta(days=1)

        rec = {
            "Unique id": f"INT-{10000 + i}",
            "Channel Name": ch,
            "Category": cat,
            "Sub-category": sub,
            "Customer Remarks": remark if i % 12 != 0 else None,
            "Order_id": f"ORD-{50000 + i}",
            "Customer_id": f"CUST-{9000 + (i % 140)}",
            "Issue_reported at": rep_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Issue_responded": resp_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Survey_response_Date": survey_dt.strftime("%Y-%m-%d"),
            "Customer_City": city,
            "Product_category": prod,
            "Item_price": price if i % 15 != 0 else None,
            "connected_handling_time": round(ht, 1),
            "Agent_name": ag,
            "Supervisor": f"Sup_{i % 3}",
            "Manager": f"Mgr_{i % 2}",
            "Tenure Bucket": tenure,
            "Agent Shift": shift,
            "CSAT Score": csat,
        }
        if include_leakage_col:
            rec["secret_csat_copy"] = csat * 2
            rec["sneaky_proxy_metric"] = csat * 10 + 3
        rows.append(rec)

    df = pd.DataFrame(rows)
    # Inject 4 duplicate rows for deduplication & leakage tests
    df = pd.concat([df, df.iloc[:4]], ignore_index=True)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")
