import importlib.util
from pathlib import Path

import pytest


pytestmark = pytest.mark.requires_data

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SITE_REGIONS_DIR = PROJECT_ROOT / "data" / "maps" / "site-regions"
FIT_SCRIPT = PROJECT_ROOT / "scripts" / "fit_site_regions.py"
SPEC = importlib.util.spec_from_file_location("fit_site_regions", FIT_SCRIPT)
assert SPEC is not None and SPEC.loader is not None
FIT_MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIT_MODULE)


def test_fitted_site_region_json_matches_committed_cache_byte_for_byte():
    first = FIT_MODULE.fit_site_regions()
    second = FIT_MODULE.fit_site_regions()

    assert first.keys() == second.keys()
    for filename in sorted(first):
        generated_text = FIT_MODULE.serialize_region_data(first[filename])
        assert generated_text == FIT_MODULE.serialize_region_data(second[filename])
        assert generated_text == (SITE_REGIONS_DIR / filename).read_text(encoding="utf-8")