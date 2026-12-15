import copy
import pathlib
import sys

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from spec_diff import CONTRACT_PATH, diff_specs  # noqa: E402

from app.main import app  # noqa: E402


def test_nfr8_ml_openapi_matches_contract() -> None:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    generated = app.openapi()
    assert diff_specs(contract, generated) == []


def test_nfr8_spec_diff_ignores_info_version() -> None:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    generated = copy.deepcopy(app.openapi())
    generated["info"]["version"] = "9.9.9-test"
    assert diff_specs(contract, generated) == []


def test_nfr8_spec_diff_detects_schema_drift() -> None:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    generated = copy.deepcopy(app.openapi())
    del generated["paths"]["/extract"]
    diffs = diff_specs(contract, generated)
    assert diffs, "expected drift when /extract path is removed"
