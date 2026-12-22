"""Find candidate researchers through the free OpenAlex API.

OpenAlex data is a starting point, not the truth: affiliations can be stale and
papers misattributed. Every candidate is checked on the web before any email.
"""

import json
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

API = "https://api.openalex.org"
TIMEOUT_SECONDS = 30
TOPICS_PER_FIELD = 3
RECENT_PAPERS = 5

# 'mid_career' skips the most famous names, who rarely answer cold email,
# and most students, who cannot supervise.
SENIORITY_FILTERS = {
    "mid_career": ("summary_stats.h_index:12-50,works_count:>30", "works_count:desc"),
    "most_cited": ("works_count:>30", "cited_by_count:desc"),
}


class OpenAlexError(RuntimeError):
    pass


def _get(path: str, params: dict, api_key: str) -> dict:
    if api_key:
        params = {**params, "api_key": api_key}
    url = f"{API}/{path}?{urllib.parse.urlencode(params, safe=':|,>')}"
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except HTTPError as error:
        raise OpenAlexError(f"OpenAlex returned {error.code} for {path}") from error
    except URLError as error:
        raise OpenAlexError(f"Could not reach OpenAlex: {error.reason}") from error


def _short_id(openalex_url: str) -> str:
    return openalex_url.rsplit("/", 1)[-1]


def _domain_of(url: str) -> str:
    host = urllib.parse.urlparse(url or "").hostname or ""
    return host.removeprefix("www.")


def find_institution(name: str, api_key: str) -> dict:
    data = _get("institutions", {"search": name, "per_page": 1}, api_key)
    if not data["results"]:
        raise OpenAlexError(f"No university matches “{name}”")
    match = data["results"][0]
    return {
        "id": _short_id(match["id"]),
        "name": match["display_name"],
        "domain": _domain_of(match.get("homepage_url")),
    }


def find_topic_ids(fields: list, api_key: str) -> list:
    topic_ids = []
    for field in fields:
        data = _get("topics", {"search": field, "per_page": TOPICS_PER_FIELD}, api_key)
        topic_ids += [_short_id(topic["id"]) for topic in data["results"]]
    if not topic_ids:
        raise OpenAlexError("None of the fields matched an OpenAlex research topic")
    return list(dict.fromkeys(topic_ids))


def find_authors(institution: dict, topic_ids: list, seniority: str, limit: int, api_key: str) -> list:
    seniority_filter, sort = SENIORITY_FILTERS[seniority]
    params = {
        "filter": (
            f"last_known_institutions.id:{institution['id']},"
            f"topics.id:{'|'.join(topic_ids)},{seniority_filter}"
        ),
        "sort": sort,
        "per_page": limit,
    }
    data = _get("authors", params, api_key)
    return [
        {
            "source_id": _short_id(author["id"]),
            "name": author["display_name"],
            "university": institution["name"],
            "university_domain": institution["domain"],
            "topics": [topic["display_name"] for topic in author.get("topics", [])[:5]],
        }
        for author in data["results"]
    ]


def recent_papers(author_id: str, api_key: str) -> list:
    params = {
        "filter": f"author.id:{author_id}",
        "sort": "publication_date:desc",
        "per_page": RECENT_PAPERS,
    }
    data = _get("works", params, api_key)
    return [
        {
            "title": work["display_name"],
            "year": work.get("publication_year"),
            "url": (work.get("primary_location") or {}).get("landing_page_url") or "",
        }
        for work in data["results"]
        if work.get("display_name")
    ]
