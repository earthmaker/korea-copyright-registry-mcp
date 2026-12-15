# korea-copyright-registry-mcp

An [MCP](https://modelcontextprotocol.io) server for the **Korea Copyright Commission registration records**
(한국저작권위원회 저작권 등록정보): about 1.18 million registered works, searchable by title, author,
current rights holder or class of work, from Claude or any other MCP client.

Typical questions it answers:

- Is there a registration for this title, and who is the registered author?
- Which works does this company hold the rights to now, including ones it acquired?
- What was registered under this class (music, characters, software) by this person?

Results come back in Korean, as registered.

## Install

You need a free data.go.kr API key with dataset
[15106731](https://www.data.go.kr/data/15106731/openapi.do) approved (approval is automatic):
sign up on data.go.kr, open the dataset page, press 활용신청, and use the key from your account page.
Either the Encoding or the Decoding form of the key works.

Claude Code:

```bash
claude mcp add korea-copyright-registry -e DATA_GO_KR_KEY=your-key -- uvx korea-copyright-registry-mcp
```

Claude Desktop or another client (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "korea-copyright-registry": {
      "command": "uvx",
      "args": ["korea-copyright-registry-mcp"],
      "env": { "DATA_GO_KR_KEY": "your-key" }
    }
  }
}
```

Or `pip install korea-copyright-registry-mcp` and run `korea-copyright-registry-mcp`. Python 3.10 or later.

## Tools

| Tool | What it does |
|---|---|
| `search_registrations` | Search by `title`, `author`, `holder` (current rights holder) and `work_class`; substring match, several combined with AND. `detail=True` adds class, registration type, registered matter, reason and holder in the same call. Paged, up to 100 rows a page. |
| `registration_detail` | One registration by id, e.g. `C-2018-022671`. |
| `raw_query` | Pass odcloud conditions yourself (`cond[FIELD::OP]`, operators EQ, LIKE, LT, LTE, GT, GTE), for date ranges or exact matches. |
| `source_status` | Is the registry reachable with your key, and how many records it holds. |

All tools are read-only.

## Read the results with these in mind

- **Registration is optional in Korea.** Copyright arises when a work is created. No record is not
  evidence that a work is unprotected, and the tools say so whenever a search comes back empty.
- **Author and rights holder are different questions.** After a transfer the author stays and the holder
  changes. One company in the registry appears 239 times as author but 806 times as holder (works it
  acquired; counted December 2026); another appears more often as author than as holder (works it transferred away). To see
  everything tied to a party, search both `author` and `holder`.
- **Classes are not normalised.** The same kind of work is filed as 음악, 음악저작물, 작곡 and others, so
  `work_class` matches loosely and no fixed list is assumed.
- **`%` and `_` are literal in `search_registrations`.** The service treats them as wildcards; left as
  they are, `100%` matches about 100 times more records than the literal title, and `_` matches the
  whole registry. `raw_query` keeps them as wildcards on purpose.
- **Large result sets are paged.** A common word such as 사랑 matches thousands of titles; the tools say
  how many match and which page to ask for next.
- The records name people (authors and holders) as the Commission publishes them. This server does not
  store anything; it queries the registry on each call.

## When something goes wrong

A failed lookup is never reported as "no results". A missing or wrong key, a network error, a gateway
error page, or an answer the server cannot interpret (the service answers an unknown field with
HTTP 200 and no data) all raise an error that starts with `No verdict:`. The key is masked in every
message.

## Data source and licence

Data: Korea Copyright Commission, "저작권등록정보서비스", published on data.go.kr as dataset 15106731
under the Korea Open Government License, Type 1 (attribution). Every result carries a source line.
This project is not affiliated with the Korea Copyright Commission or data.go.kr.

Code: MIT.

## Development

```bash
pip install -e ".[test]"
pytest              # offline tests, no network
pytest -m live      # against the real service; needs DATA_GO_KR_KEY
```
