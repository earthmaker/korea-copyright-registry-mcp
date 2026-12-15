"""Offline tests: requests.get is replaced by fakes."""

import pytest

from korea_copyright_registry_mcp import server as S


class Resp:
    def __init__(self, js=None, status=200, text=None):
        self._js, self.status_code = js, status
        self.text = text if text is not None else ("" if js is None else str(js))

    def json(self):
        if self._js is None:
            raise ValueError("no json")
        return self._js


def rec(i, title="진달래", author="김소월"):
    return {"REG_ID": f"C-2099-{i:06d}", "CONT_TITLE": title, "AUTHOR_NAME": author,
            "REG_DATE": "2099-01-01", "CONT_CLASS_NAME": "어문", "DISPOSAL_NAME": "권리자A"}


def ok(rows, match=None, page=1, per=10):
    return Resp({"currentCount": len(rows), "data": rows, "matchCount": len(rows) if match is None else match,
                 "page": page, "perPage": per, "totalCount": 1186663})


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_KEY", "SECRETKEY123+/=")


def fake(monkeypatch, resp):
    calls = []

    def get(url, params=None, headers=None, timeout=None):
        calls.append((url, dict(params or {}), dict(headers or {})))
        if isinstance(resp, Exception):
            raise resp
        return resp(params) if callable(resp) else resp
    monkeypatch.setattr(S.requests, "get", get)
    return calls


def test_search_builds_literal_like_conditions(monkeypatch):
    calls = fake(monkeypatch, ok([rec(1)]))
    out = S.search_registrations(title="100%_x", author="김")
    url, params, headers = calls[0]
    assert url.endswith(S.OP_LIST)
    assert params["cond[CONT_TITLE::LIKE]"] == "100\\%\\_x"
    assert params["cond[AUTHOR_NAME::LIKE]"] == "김"
    assert headers["Authorization"].startswith("Infuser ")
    assert "C-2099-000001" in out and S.SOURCE_LINE in out


def test_detail_switches_operation_and_shows_fields(monkeypatch):
    calls = fake(monkeypatch, ok([rec(1)]))
    out = S.search_registrations(holder="권리자", detail=True)
    assert calls[0][0].endswith(S.OP_DETAIL)
    assert "rights holder: 권리자A" in out and "Note:" not in out


def test_hidden_axis_note(monkeypatch):
    fake(monkeypatch, ok([rec(1)]))
    out = S.search_registrations(work_class="음악")
    assert out.startswith("Note: filtered by work class")


def test_more_pages_hint_and_numbering(monkeypatch):
    fake(monkeypatch, ok([rec(i) for i in range(11, 21)], match=81, page=2))
    out = S.search_registrations(title="진달래", page=2)
    assert "showing 11-20" in out and "page=3" in out
    assert "\n11. C-2099-000011" in out


def test_zero_result_is_not_a_protection_claim(monkeypatch):
    fake(monkeypatch, ok([], match=0))
    out = S.search_registrations(title="없는제목")
    assert "No matching registration" in out and "not evidence" in out


def test_page_past_end_is_not_zero(monkeypatch):
    fake(monkeypatch, ok([], match=81, page=99))
    out = S.search_registrations(title="진달래", page=99)
    assert "past the last page (9)" in out and "No matching" not in out


def test_missing_data_field_is_no_verdict(monkeypatch):
    fake(monkeypatch, Resp({"code": 0, "msg": "정상"}))
    with pytest.raises(S.NoVerdict, match="no 'data' field"):
        S.search_registrations(title="x")


@pytest.mark.parametrize("resp,pat", [
    (Resp({"code": -4, "msg": "등록되지 않은 인증키 입니다."}, 401), "HTTP 401.*key is wrong"),
    (Resp(None, 502, "<html>bad gateway</html>"), "HTTP 502, not JSON"),
    (Resp({"data": "oops"}), "not a list"),
])
def test_failures_are_no_verdict(monkeypatch, resp, pat):
    fake(monkeypatch, resp)
    with pytest.raises(S.NoVerdict, match=pat):
        S.search_registrations(title="x")


def test_network_error_never_shows_key(monkeypatch):
    fake(monkeypatch, S.requests.ConnectionError("Infuser SECRETKEY123+/= failed; serviceKey=SECRETKEY123%2B%2F%3D"))
    with pytest.raises(S.NoVerdict) as ei:
        S.registration_detail("C-2018-022671")
    assert "SECRET" not in str(ei.value) and "No verdict" in str(ei.value)
    assert ei.value.__cause__ is None and ei.value.__context__ is None


def test_no_key_is_no_verdict_and_status_says_so(monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_KEY")
    with pytest.raises(S.NoVerdict, match="DATA_GO_KR_KEY is not set"):
        S.search_registrations(title="x")
    assert "not set" in S.source_status()


def test_detail_by_id(monkeypatch):
    calls = fake(monkeypatch, ok([rec(5)]))
    out = S.registration_detail(" C-2099-000005 ")
    assert calls[0][1]["cond[REG_ID::EQ]"] == "C-2099-000005"
    assert "work class: 어문" in out
    fake(monkeypatch, ok([], match=0))
    assert "No registration with id" in S.registration_detail("C-0000-000000")


@pytest.mark.parametrize("call", [
    lambda: S.search_registrations(),
    lambda: S.search_registrations(title="  "),
    lambda: S.search_registrations(title="x", limit=0),
    lambda: S.search_registrations(title="x", limit=101),
    lambda: S.search_registrations(title="x", page=0),
    lambda: S.registration_detail("C 2018"),
    lambda: S.raw_query("dropTable"),
    lambda: S.raw_query(conditions_json="[1]"),
    lambda: S.raw_query(conditions_json="{bad"),
    lambda: S.raw_query(conditions_json='{"serviceKey": "x"}'),
    lambda: S.raw_query(conditions_json='{"page": 5}'),
])
def test_bad_input_is_refused_without_a_request(monkeypatch, call):
    calls = fake(monkeypatch, ok([rec(1)]))
    out = call()
    assert isinstance(out, str) and not calls


def test_raw_query_passes_conditions_and_paging(monkeypatch):
    calls = fake(monkeypatch, ok([rec(1)]))
    S.raw_query(S.OP_DETAIL, '{"cond[REG_DATE::GTE]": "2020-01-01"}', limit=5, page=2)
    p = calls[0][1]
    assert p["cond[REG_DATE::GTE]"] == "2020-01-01" and p["page"] == 2 and p["perPage"] == 5


def test_status_reachable_and_redacted(monkeypatch):
    fake(monkeypatch, ok([rec(1)]))
    out = S.source_status()
    assert "reachable, 1186663" in out and "SECRET" not in out
    fake(monkeypatch, Resp({"code": -4, "msg": "key SECRETKEY123+/= unknown"}, 401))
    out = S.source_status()
    assert "ERROR" in out and "SECRET" not in out


def test_line_breaks_in_values_are_flattened(monkeypatch):
    r = rec(1); r["REG_REASON"] = "저작자 : 김소월,\n창작 : 2018.08.24"
    fake(monkeypatch, ok([r]))
    out = S.registration_detail("C-2099-000001")
    assert "reason: 저작자 : 김소월, 창작 : 2018.08.24" in out


# ---- failure modes added after external review ----------------------------------------
@pytest.mark.parametrize("body", [
    {"data": None, "matchCount": 0}, {"data": "", "matchCount": 0}, {"data": {}, "matchCount": 0},
    {"data": 0, "matchCount": 0}, {"data": False, "matchCount": 0},
    {"code": -1, "msg": "error", "data": []}, {"code": -4, "msg": "x", "data": [], "matchCount": 0},
    {"data": []}, {"data": [], "matchCount": None}, {"data": [], "matchCount": -1},
    {"data": ["error"], "matchCount": 0}, {"data": [None, {"REG_ID": "x"}], "matchCount": 2},
])
def test_malformed_200_is_no_verdict_not_zero(monkeypatch, body):
    fake(monkeypatch, Resp(body))
    with pytest.raises(S.NoVerdict):
        S.search_registrations(title="x")


def test_counted_but_empty_page_is_no_verdict(monkeypatch):
    fake(monkeypatch, ok([], match=10))
    with pytest.raises(S.NoVerdict, match="returned no rows for page 1"):
        S.search_registrations(title="x")
    fake(monkeypatch, ok([], match=1))
    with pytest.raises(S.NoVerdict):
        S.registration_detail("C-2018-022671")


@pytest.mark.parametrize("leak", ["SECRETKEY123%2b%2f%3d", "SECRETKEY123%2B/%3D", "secretkey123+/=".upper(),
                                  "infuser SECRETKEY123+/="])
def test_key_forms_are_redacted(leak):
    assert "SECRET" not in S._redact(f"error: {leak} end")


def test_cut_happens_after_redaction(monkeypatch):
    fake(monkeypatch, Resp(None, 500, "x" * 190 + "SECRETKEY123+/=" + "y" * 50))
    with pytest.raises(S.NoVerdict) as ei:
        S.search_registrations(title="x")
    assert "SECRET" not in str(ei.value)


@pytest.mark.parametrize("bad", ["여기에_인증키", "abc def", "%20", "KEY%0A\x01"])
def test_unusable_key_is_no_verdict_without_request(monkeypatch, bad):
    monkeypatch.setenv("DATA_GO_KR_KEY", bad)
    calls = fake(monkeypatch, ok([rec(1)]))
    if bad == "%20":
        with pytest.raises(S.NoVerdict, match="not set"):
            S.search_registrations(title="x")
    else:
        with pytest.raises(S.NoVerdict, match="spaces, control characters or non-ASCII|not set"):
            S.search_registrations(title="x")
    assert not calls
    assert "ERROR" in S.source_status() or "not set" in S.source_status()


def test_prefix_and_source_line_survive_a_short_key(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_KEY", "No")
    fake(monkeypatch, Resp({"code": -4, "msg": "bad No"}, 401))
    with pytest.raises(S.NoVerdict) as ei:
        S.search_registrations(title="x")
    assert str(ei.value).startswith("No verdict:")
    monkeypatch.setenv("DATA_GO_KR_KEY", "15106731")
    fake(monkeypatch, ok([rec(1)]))
    assert S.SOURCE_LINE in S.source_status()


def test_detail_never_offers_a_page_argument(monkeypatch):
    fake(monkeypatch, ok([rec(i) for i in range(1, 6)], match=7))
    out = S.registration_detail("C-2099-000001")
    assert "page=" not in out


@pytest.mark.parametrize("v", ["null", "true", '["a", "b"]', '{"a": 1}'])
def test_raw_query_rejects_non_scalar_values(monkeypatch, v):
    calls = fake(monkeypatch, ok([rec(1)]))
    out = S.raw_query(conditions_json='{"cond[CONT_TITLE::EQ]": %s}' % v)
    assert "strings or numbers" in out and not calls
