"""Live tests against the real service. Run with: pytest -m live (needs DATA_GO_KR_KEY)."""

import os

import pytest

from korea_copyright_registry_mcp import server as S

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not os.environ.get("DATA_GO_KR_KEY"), reason="DATA_GO_KR_KEY not set")]


def test_status():
    out = S.source_status()
    assert "reachable" in out


def test_search_and_detail_agree():
    out = S.search_registrations(title="진달래", limit=3)
    assert "matching registration" in out
    rid = out.split("\n1. ", 1)[1].split(" |", 1)[0]
    d = S.registration_detail(rid)
    assert rid in d and "registration type" in d


def test_literal_percent():
    wild = S.raw_query(conditions_json='{"cond[CONT_TITLE::LIKE]": "100%"}', limit=1)
    lit = S.search_registrations(title="100%", limit=1)
    n = lambda s: int(s.split(" matching", 1)[0].replace(",", ""))
    assert n(lit) < n(wild)


def test_unknown_field_is_no_verdict():
    with pytest.raises(S.NoVerdict):
        S.raw_query(conditions_json='{"cond[NOPE::LIKE]": "x"}')


def test_page_past_end():
    assert "past the last page" in S.search_registrations(title="진달래", page=999999)
