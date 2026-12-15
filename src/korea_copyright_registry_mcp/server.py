"""MCP server for the Korea Copyright Commission registration records.

Source
  data.go.kr dataset 15106731, "한국저작권위원회_저작권등록정보서비스", served by the odcloud gateway
  (https://api.odcloud.kr/api/CpyrRegInforService/v1). About 1.18 million registrations.
  Free; needs DATA_GO_KR_KEY with that dataset approved (approval is automatic).
  The data are public works under the Korea Open Government License, Type 1 (attribution):
  every result carries a source line.

All tools are read-only. Titles and names are returned in Korean, as registered.

Two things the registry does not tell you, stated in every tool description:
  * In Korea, registration is not what creates copyright. "Not registered" is not "not protected".
  * The record names the author (who made it) and the current rights holder (who holds it now).
    They differ after a transfer, so a search by one axis misses works found only on the other.
"""

from __future__ import annotations

import json
import os
import re
from typing import Optional

import requests
from mcp.server.fastmcp import FastMCP

from . import __version__

mcp = FastMCP("korea-copyright-registry")

BASE = "https://api.odcloud.kr/api/CpyrRegInforService/v1"
OP_LIST = "getCpyrRegInforUniList"
OP_DETAIL = "getCpyrRegInforUniDetail"
OPS = (OP_LIST, OP_DETAIL)
USER_AGENT = (f"korea-copyright-registry-mcp/{__version__} "
              "(+https://github.com/earthmaker/korea-copyright-registry-mcp)")
MAX_PER_PAGE = 100
SOURCE_LINE = ("Source: Korea Copyright Commission registration records (data.go.kr 15106731), "
               "Korea Open Government License Type 1 (attribution).")
_READONLY = {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True}

# (argument, record field, label, does the list operation return this field?)
AXES = (
    ("title", "CONT_TITLE", "title", True),
    ("author", "AUTHOR_NAME", "author", True),
    ("holder", "DISPOSAL_NAME", "rights holder", False),
    ("work_class", "CONT_CLASS_NAME", "work class", False),
)
DETAIL_FIELDS = (
    ("CONT_CLASS_NAME", "work class"),
    ("REG_PART1_NAME", "registration type"),
    ("REG_PART2_NAME", "registered matter"),
    ("REG_REASON", "reason"),
    ("DISPOSAL_NAME", "rights holder"),
)


class NoVerdict(RuntimeError):
    """The registry could not be asked. This is not an empty result."""


def _key() -> str:
    """data.go.kr shows each key in two forms. The URL-encoded one goes into a header here,
    where nothing decodes it, so it is decoded first; the plain one passes through unchanged."""
    from urllib.parse import unquote
    k = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    return (unquote(k) if "%" in k else k).strip()


def _lower_escapes(s: str) -> str:
    return re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), s)


def _redact(text: str) -> str:
    """The key travels in a header, but an echoed request or error must never show it.
    Applied to dynamic text only (server answers, exception messages), never to our own wording."""
    from urllib.parse import quote
    raw = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    forms: set[str] = set()
    for v in {raw, _key()}:
        if not v:
            continue
        forms.add(v)
        for q in (quote(v, safe=""), quote(v, safe="/"), quote(quote(v, safe=""), safe="")):
            forms |= {q, _lower_escapes(q)}
    text = str(text)
    for f in sorted(forms, key=len, reverse=True):  # longest first: a short form never splits a long one
        text = text.replace(f, "***")
    text = re.sub(r"(Infuser\s+)\S+", r"\1***", text, flags=re.IGNORECASE)
    return re.sub(r"(serviceKey=)[^&\s'\"]+", r"\1***", text, flags=re.IGNORECASE)


def _clip(text: str, n: int) -> str:
    """Redact first, then cut: cutting first can leave half a key that no longer matches."""
    return _redact(text)[:n]


NO_VERDICT_PREFIX = ("No verdict: could not query the Korea Copyright Commission registry "
                     "(this is not an absence): ")


def _no_verdict(err: str) -> NoVerdict:
    return NoVerdict(NO_VERDICT_PREFIX + _redact(err))


def _key_problem(key: str) -> str:
    if not key:
        return ("DATA_GO_KR_KEY is not set. Get a free key on data.go.kr and request "
                "dataset 15106731 (approved automatically).")
    if not key.isascii() or any(c.isspace() or ord(c) < 32 for c in key):
        return ("DATA_GO_KR_KEY contains spaces, control characters or non-ASCII characters; "
                "paste the key exactly as data.go.kr shows it.")
    return ""


def _call(operation: str, params: dict) -> tuple[list[dict], dict]:
    """One request. Returns (rows, meta). Raises NoVerdict when nothing trustworthy came back.

    odcloud answers an unknown condition field or operator with HTTP 200 and {"code":0,"msg":"정상"}
    and no "data" key at all. Read as "no results" it would be indistinguishable from a real zero,
    so only a list in "data" together with a non-negative matchCount is accepted as an answer."""
    key = _key()
    problem = _key_problem(key)
    if problem:
        raise _no_verdict(problem)
    p = {**params, "returnType": "JSON"}
    headers = {"User-Agent": USER_AGENT, "Authorization": "Infuser " + key}
    failure = ""
    try:
        r = requests.get(f"{BASE}/{operation}", params=p, headers=headers, timeout=60)
    except requests.RequestException as e:
        failure = f"{type(e).__name__}: {e}"
    if failure:  # raised outside the except block, so the original exception (and its request
        raise _no_verdict(failure)  # headers, key included) is not attached as __context__
    try:
        j = r.json()
        bad_json = False
    except ValueError:
        bad_json = True
    if bad_json:
        raise _no_verdict(f"HTTP {r.status_code}, not JSON: {_clip(r.text, 200)}")
    code = j.get("code") if isinstance(j, dict) else None
    if r.status_code != 200 or not isinstance(j, dict):
        msg = j.get("msg") if isinstance(j, dict) else ""
        hint = (" The key is wrong, or dataset 15106731 is not approved for it."
                if r.status_code in (401, 403) else "")
        raise _no_verdict(f"HTTP {r.status_code} code={code} {msg}.{hint}")
    if "data" not in j:
        raise _no_verdict("the answer has no 'data' field "
                          f"({_clip(json.dumps(j, ensure_ascii=False), 160)}). A condition field or "
                          "operator was probably not recognised (odcloud still answers HTTP 200).")
    if code not in (None, 0, "0"):
        raise _no_verdict(f"the service reported code={code} {j.get('msg', '')}")
    rows = j["data"]
    if not isinstance(rows, list):
        raise _no_verdict("'data' is not a list; the format may have changed")
    if any(not isinstance(x, dict) for x in rows):
        raise _no_verdict("entries in 'data' are not records; the format may have changed")
    match = _int(j.get("matchCount"))
    if match is None or match < 0:
        raise _no_verdict(f"matchCount is missing or invalid ({j.get('matchCount')!r}); "
                          "the result cannot be told apart from an error")
    meta = {k: j.get(k) for k in ("totalCount", "currentCount", "page", "perPage")}
    meta["matchCount"] = match
    return rows, meta


def literal_like(value: str) -> str:
    """Make a LIKE value literal. odcloud treats % and _ as wildcards and supports backslash escapes:
    unescaped, '100%' matched 5,657 records instead of 58 (December 2026), and '_' matches the whole registry."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _int(v) -> Optional[int]:
    try:
        return int(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _one_line(v) -> str:
    """Registry values may hold line breaks; keep one record on its own lines."""
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _fmt(rows: list[dict], meta: dict, page: int, per_page: int, detail: bool,
         paginated: bool = True) -> str:
    match = _int(meta.get("matchCount"))
    first = (page - 1) * per_page + 1
    if rows:
        head = (f"{match if match is not None else '?'} matching registration(s); "
                f"showing {first}-{first + len(rows) - 1} (page {page}, {per_page} per page).")
    else:
        head = f"{match if match is not None else '?'} matching registration(s)."
    lines = [head]
    if match is not None and rows and first + len(rows) - 1 < match:
        lines.append(f"More remain: call again with page={page + 1}." if paginated else
                     f"{match - len(rows)} more not shown; use raw_query with this id to page through them.")
    for i, d in enumerate(rows, first):
        line = (f"{i}. {_one_line(d.get('REG_ID'))} | {_one_line(d.get('CONT_TITLE'))} | "
                f"author: {_one_line(d.get('AUTHOR_NAME'))} | registered {_one_line(d.get('REG_DATE'))}")
        if detail:
            extra = [f"{label}: {_one_line(d[k])}" for k, label in DETAIL_FIELDS if d.get(k)]
            if extra:
                line += "\n   " + " | ".join(extra)
        lines.append(line)
    lines.append(SOURCE_LINE)
    return "\n".join(lines)


def _empty(meta: dict, page: int, per_page: int) -> str:
    match = meta["matchCount"]
    if match == 0:
        return ("No matching registration. This is not evidence that the work is unprotected: in Korea "
                "copyright arises on creation, and registration is optional.\n" + SOURCE_LINE)
    last = -(-match // per_page)
    if page > last:
        return (f"{match} matching registration(s), but page {page} is past the last page ({last}). "
                f"Ask for page {last} or lower.\n{SOURCE_LINE}")
    raise _no_verdict(f"the service counted {match} matches but returned no rows for page {page} "
                      f"of {last}")


def _paging(limit: int, page: int) -> Optional[str]:
    if limit < 1 or limit > MAX_PER_PAGE:
        return f"limit must be between 1 and {MAX_PER_PAGE}."
    if page < 1:
        return "page must be 1 or more."
    return None


@mcp.tool(annotations=_READONLY)
def search_registrations(title: str = "", author: str = "", holder: str = "", work_class: str = "",
                         detail: bool = False, limit: int = 10, page: int = 1) -> str:
    """[read-only] Search Korean copyright registrations (Korea Copyright Commission, ~1.18 million).

    Give at least one of (substring match, Korean as registered; several are combined with AND):
      title: the registered title of the work (제호), e.g. "진달래".
      author: who created it (저작자).
      holder: who holds the rights now (권리자). Not a synonym of author: after a transfer the two
        differ. One company had 239 registrations as author but 806 as holder (December 2026); another had more as
        author than as holder (works it transferred away). To see everything tied to a party, search
        both axes.
      work_class: the class of work (저작물분류), e.g. "음악", "캐릭터", "컴퓨터프로그램". The vocabulary is
        not normalised (the same kind of work appears as "음악", "음악저작물", "작곡"), so match loosely.
    detail: False lists registration id, title, author and date. True adds work class, registration
      type, registered matter, reason and rights holder in the same call (rows are about 3x larger).
      When filtering by holder or work_class, use detail=True to see why each row matched.
    limit: rows per page, 1-100. page: page number; large result sets need several pages.
    % and _ in the search words are taken literally (they are not wildcards).

    Registration is optional in Korea: an absent record does not mean a work is unprotected."""
    err = _paging(limit, page)
    if err:
        return err
    values = {"title": title, "author": author, "holder": holder, "work_class": work_class}
    given = [ax for ax in AXES if (values[ax[0]] or "").strip()]
    if not given:
        return "Give at least one of title, author, holder or work_class."
    cond = {f"cond[{field}::LIKE]": literal_like(values[arg].strip()) for arg, field, _l, _s in given}
    rows, meta = _call(OP_DETAIL if detail else OP_LIST, {**cond, "page": page, "perPage": limit})
    if not rows:
        return _empty(meta, page, limit)
    out = _fmt(rows, meta, page, limit, detail)
    hidden = [label for _a, _f, label, shown in given if not shown]
    if hidden and not detail:
        out = (f"Note: filtered by {' and '.join(hidden)}, which the plain list does not show; "
               "use detail=True to see why each row matched.\n" + out)
    return out


_REG_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{2,29}")


@mcp.tool(annotations=_READONLY)
def registration_detail(registration_id: str) -> str:
    """[read-only] One registration by its id (e.g. "C-2018-022671"): title, author, date, work class,
    registration type, registered matter, reason and rights holder."""
    rid = (registration_id or "").strip()
    if not _REG_ID_RE.fullmatch(rid):
        return "registration_id must look like C-2018-022671 (letters, digits and hyphens)."
    rows, meta = _call(OP_DETAIL, {"cond[REG_ID::EQ]": rid, "page": 1, "perPage": MAX_PER_PAGE})
    if not rows:
        if meta["matchCount"] != 0:
            raise _no_verdict(f"the service counted {meta['matchCount']} matches for {rid} but returned no rows")
        return (f"No registration with id {rid}. Check the id; ids are exact (an id from another "
                f"registry will not match).\n{SOURCE_LINE}")
    return _fmt(rows, meta, 1, MAX_PER_PAGE, detail=True, paginated=False)


@mcp.tool(annotations=_READONLY)
def raw_query(operation: str = OP_LIST, conditions_json: str = "{}", limit: int = 10, page: int = 1) -> str:
    """[read-only] Expert escape hatch: pass odcloud conditions yourself.

    operation: getCpyrRegInforUniList (4 fields) | getCpyrRegInforUniDetail (all fields).
    conditions_json: a JSON object whose keys are odcloud conditions, e.g.
      {"cond[CONT_TITLE::LIKE]": "사랑", "cond[REG_DATE::GTE]": "2020-01-01"}.
      Fields: REG_ID, CONT_TITLE, AUTHOR_NAME, REG_DATE, CONT_CLASS_NAME, REG_PART1_NAME, REG_PART2_NAME,
      REG_REASON, DISPOSAL_NAME. Operators: EQ, LIKE, LT, LTE, GT, GTE. Unlike search_registrations,
      % and _ here are wildcards. Only cond[...] keys are accepted; page and size come from the arguments.
    An unknown field or operator is reported as an error (the service itself answers with HTTP 200)."""
    if operation not in OPS:
        return f"operation must be one of {', '.join(OPS)}."
    err = _paging(limit, page)
    if err:
        return err
    try:
        cond = json.loads(conditions_json or "{}")
    except json.JSONDecodeError as e:
        return f"conditions_json is not valid JSON: {e}"
    if not isinstance(cond, dict):
        return "conditions_json must be a JSON object."
    bad = [k for k in cond if not re.fullmatch(r"cond\[[A-Z0-9_]+::[A-Z]+\]", str(k))]
    if bad:
        return f"Only keys of the form cond[FIELD::OP] are accepted; got {bad[:3]}."
    bad_vals = [k for k, v in cond.items() if isinstance(v, bool) or not isinstance(v, (str, int, float))]
    if bad_vals:
        return f"Condition values must be strings or numbers; got another type for {bad_vals[:3]}."
    rows, meta = _call(operation, {**{k: str(v) for k, v in cond.items()}, "page": page, "perPage": limit})
    if not rows:
        return _empty(meta, page, limit)
    return _fmt(rows, meta, page, limit, detail=operation == OP_DETAIL)


@mcp.tool(annotations=_READONLY)
def source_status() -> str:
    """[read-only] Is the registry reachable with the configured key, and how many records does it hold?"""
    lines = [f"korea-copyright-registry-mcp {__version__}"]
    if not _key():
        lines.append("  DATA_GO_KR_KEY: not set. Get a free key on data.go.kr and request dataset "
                     "15106731 (approved automatically).")
        return "\n".join(lines)
    try:
        _rows, meta = _call(OP_LIST, {"page": 1, "perPage": 1})
        lines.append(f"  registry: reachable, {_redact(str(meta.get('totalCount')))} registrations")
    except NoVerdict as e:
        lines.append(f"  registry: ERROR {e}")  # already redacted where it was built
    lines.append("  " + SOURCE_LINE)
    return "\n".join(lines)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
