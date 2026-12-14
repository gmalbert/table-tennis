"""Archive timestamped table-tennis odds. Odds-API.io is the default.

Required environment: ODDS_API_IO_KEY. Optional settings:
ODDS_API_IO_URL (API base URL; defaults to https://api.odds-api.io/v3) and
ODDS_API_IO_BOOKMAKERS (comma-separated provider bookmaker names; defaults to
the bookmakers selected for the API key).

Set ODDS_SYNC_PROVIDER=moviodds with MOVIODDS_API_KEY to use Bet365 prices
matched against processed/upcoming_enriched.json. For a read-only check, add
--dry-run to report fixture and market coverage without writing the archive.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

import requests

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from models.audit_store import append_odds
from models.frontier_model import canonical_event_key


DEFAULT_API_URL = "https://api.odds-api.io/v3"
MOVIODDS_URL = "https://moviodds.com/odds"
MOVIODDS_MATCH_GROUP = "920000"
MOVIODDS_LEAGUES = ("Setka Cup", "Czech Liga Pro", "TT Elite Series", "TT Cup")
UPCOMING_PATH = ROOT / "processed" / "upcoming_enriched.json"
FIXTURE_TIME_TOLERANCE = timedelta(minutes=5)
EVENT_BATCH_SIZE = 10
MAX_ODDS_BATCHES_PER_RUN = 95
EVENTS_PER_RUN = EVENT_BATCH_SIZE * MAX_ODDS_BATCHES_PER_RUN
MAX_REQUESTS_PER_RUN = 100
MAX_REQUEST_ATTEMPTS = 4
RETRYABLE_STATUS_CODES = {500, 502, 503, 504}


class QuotaReached(RuntimeError):
    """Stop this snapshot without failing the rest of the scheduled workflow."""


@dataclass
class RequestBudget:
    """Bound HTTP attempts and honor a smaller provider-reported allowance."""

    remaining: int = MAX_REQUESTS_PER_RUN

    def consume(self) -> None:
        if self.remaining <= 0:
            raise QuotaReached("Odds-API.io request budget exhausted; try again next scheduled run")
        self.remaining -= 1

    def update(self, response: requests.Response) -> None:
        # This also accounts for other clients/runs sharing the same API key.
        value = response.headers.get("X-RateLimit-Remaining")
        try:
            remaining = int(value)
        except (TypeError, ValueError):
            return
        self.remaining = min(self.remaining, max(0, remaining))


def _records(payload: object, label: str) -> list[dict[str, Any]]:
    """Return records from an API array or a conventional wrapped response."""
    records = payload
    if isinstance(payload, dict):
        records = payload.get("events", payload.get("data", payload.get("bookmakers")))
    if not isinstance(records, list):
        raise ValueError(f"Odds-API.io returned an unexpected {label} response")
    return [record for record in records if isinstance(record, dict)]


def _get_json(
    session: requests.Session,
    base_url: str,
    path: str,
    params: dict[str, object],
    budget: RequestBudget | None = None,
) -> object:
    budget = budget if budget is not None else RequestBudget()
    for attempt in range(MAX_REQUEST_ATTEMPTS):
        budget.consume()
        try:
            response = session.get(f"{base_url}/{path.lstrip('/')}", params=params, timeout=30)
        except (requests.Timeout, requests.ConnectionError):
            # Requests exceptions can include the URL and its API key.
            if attempt == MAX_REQUEST_ATTEMPTS - 1 or budget.remaining <= 0:
                raise RuntimeError(f"Odds-API.io {path} request failed after a network error") from None
            reason = "a network error"
        else:
            budget.update(response)
            if (
                response.status_code not in RETRYABLE_STATUS_CODES
                or attempt == MAX_REQUEST_ATTEMPTS - 1
                or budget.remaining <= 0
            ):
                break
            reason = f"HTTP {response.status_code}"
            response.close()
        delay = 2 ** (attempt + 1)
        print(f"Odds-API.io {path} returned {reason}; retrying in {delay}s.")
        time.sleep(delay)

    if not response.ok:
        # Do not include the request URL in errors: it contains the API key.
        detail = ""
        try:
            error_payload = response.json()
            if isinstance(error_payload, dict):
                detail = str(error_payload.get("error") or error_payload.get("message") or "")
        except ValueError:
            pass
        detail = detail.replace(str(params.get("apiKey", "")), "[redacted]")
        suffix = f": {detail}" if detail else ""
        message = f"Odds-API.io {path} request failed with HTTP {response.status_code}{suffix}"
        if response.status_code == 429:
            budget.remaining = 0
            raise QuotaReached(message)
        raise RuntimeError(message)
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"Odds-API.io {path} returned invalid JSON") from exc


def _selected_bookmakers(payload: object) -> list[str]:
    if isinstance(payload, dict):
        for key in ("selectedBookmakers", "selected", "bookmakers", "data"):
            if key in payload:
                payload = payload[key]
                break
    if not isinstance(payload, list):
        return []

    names: list[str] = []
    for bookmaker in payload:
        name = (bookmaker.get("name") or bookmaker.get("bookmaker")) if isinstance(bookmaker, dict) else bookmaker
        if name:
            value = str(name).strip()
            if value and value not in names:
                names.append(value)
    return names


def _as_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _american_odds(decimal_odds: float | None) -> float | None:
    if decimal_odds is None or decimal_odds <= 1:
        return None
    if decimal_odds >= 2:
        return round((decimal_odds - 1) * 100, 2)
    return round(-100 / (decimal_odds - 1), 2)


def _event_key(event: dict[str, Any]) -> tuple[str, str, str]:
    provider_event_id = str(event.get("id") or event.get("event_id") or "")
    home_name = str(event.get("home") or event.get("home_team") or event.get("homeTeam") or "")
    away_name = str(event.get("away") or event.get("away_team") or event.get("awayTeam") or "")
    start_time = str(
        event.get("date")
        or event.get("commence_time")
        or event.get("start_time")
        or event.get("startTimestamp")
        or ""
    )
    league = event.get("league")
    if isinstance(league, dict):
        league = league.get("name", "")
    key = (
        canonical_event_key(start_time, home_name, away_name, str(league or ""))
        if home_name and away_name and start_time
        else f"oddsapi:{provider_event_id}"
    )
    return key, home_name, away_name


def _append_row(
    rows: list[dict[str, object]],
    event_key: str,
    observed_at: str,
    bookmaker: str,
    market: str,
    selection: str,
    line: object,
    decimal_odds: float | None,
    american_odds: float | None,
    raw: object,
    source: str = "odds-api.io",
) -> None:
    if not selection or (decimal_odds is None and american_odds is None):
        return
    raw_id = f"{event_key}|{observed_at}|{bookmaker}|{market}|{selection}|{line}"
    rows.append(
        {
            "snapshot_id": "odd_" + sha256(raw_id.encode("utf-8")).hexdigest()[:24],
            "event_key": event_key,
            "observed_at": observed_at,
            "bookmaker": bookmaker,
            "market": market,
            "selection": selection,
            "line": _as_float(line),
            "american_odds": american_odds,
            "decimal_odds": decimal_odds,
            "source": source,
            "raw": raw,
        }
    )


def _market_rows(
    rows: list[dict[str, object]],
    event_key: str,
    home_name: str,
    away_name: str,
    observed_at: str,
    bookmaker: str,
    market: dict[str, Any],
) -> None:
    market_name = str(market.get("name") or market.get("key") or market.get("market") or "unknown")
    quotes = market.get("odds") or market.get("outcomes") or market.get("selections") or []
    if isinstance(quotes, dict):
        quotes = [quotes]
    if not isinstance(quotes, list):
        return

    aliases = {
        "home": home_name or "home",
        "away": away_name or "away",
        "draw": "draw",
        "over": "over",
        "under": "under",
        "yes": "yes",
        "no": "no",
        "odd": "odd",
        "even": "even",
        "1x": "1X",
        "12": "12",
        "x2": "X2",
    }
    price_fields = set(aliases)
    ignored_fields = {
        "hdp", "max", "line", "point", "label", "name", "selection", "description",
        "link", "homelink", "awaylink", "drawlink", "updatedat", "updated_at",
    }

    for quote in quotes:
        if not isinstance(quote, dict):
            continue

        # Keep compatibility with the older normalized payload shape.
        legacy_selection = quote.get("name") or quote.get("selection")
        legacy_decimal = _as_float(quote.get("decimal") or quote.get("price"))
        legacy_american = _as_float(quote.get("american") or quote.get("price_american"))
        if legacy_selection:
            _append_row(
                rows, event_key, observed_at, bookmaker, market_name, str(legacy_selection),
                quote.get("line") or quote.get("point") or market.get("line"),
                legacy_decimal, legacy_american, quote,
            )
            continue

        line = quote.get("hdp", quote.get("max", quote.get("line", quote.get("point"))))
        label = quote.get("label")
        labeled_price = _as_float(quote.get("odds"))
        if label and labeled_price is not None:
            _append_row(
                rows, event_key, observed_at, bookmaker, market_name, str(label), line,
                labeled_price, _american_odds(labeled_price), quote,
            )

        for field, raw_price in quote.items():
            field_key = str(field).casefold()
            if field_key not in price_fields or field_key in ignored_fields:
                continue
            decimal_odds = _as_float(raw_price)
            if decimal_odds is None:
                continue
            _append_row(
                rows, event_key, observed_at, bookmaker, market_name, aliases[field_key], line,
                decimal_odds, _american_odds(decimal_odds), quote,
            )


def normalize(payload: object, observed_at: str) -> list[dict[str, object]]:
    """Normalize Odds-API.io event odds into append_odds rows."""
    events = _records(payload, "odds")
    rows: list[dict[str, object]] = []
    for event in events:
        event_key, home_name, away_name = _event_key(event)
        bookmakers = event.get("bookmakers") or event.get("odds") or []

        # Odds-API.io's current shape maps bookmaker names to market arrays.
        if isinstance(bookmakers, dict):
            bookmaker_entries = bookmakers.items()
        elif isinstance(bookmakers, list):
            bookmaker_entries = (
                (str(book.get("name") or book.get("bookmaker") or "unknown"), book.get("markets") or [book])
                for book in bookmakers if isinstance(book, dict)
            )
        else:
            continue

        for bookmaker_name, markets in bookmaker_entries:
            if isinstance(markets, dict):
                markets = [markets]
            if not isinstance(markets, list):
                continue
            for market in markets:
                if isinstance(market, dict):
                    _market_rows(
                        rows, event_key, home_name, away_name, observed_at,
                        str(bookmaker_name), market,
                    )
    return rows



def _moviodds_board(session: requests.Session, key: str) -> list[dict[str, Any]]:
    try:
        response = session.get(
            MOVIODDS_URL,
            params={"sport": "table_tennis", "groups": MOVIODDS_MATCH_GROUP},
            headers={"X-API-Key": key},
            timeout=30,
            allow_redirects=False,
        )
    except requests.RequestException:
        raise RuntimeError("MoviOdds request failed after a network error") from None
    if response.status_code != 200:
        raise RuntimeError(f"MoviOdds request failed with HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("MoviOdds returned invalid JSON") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise RuntimeError("MoviOdds returned an unexpected matches response")
    if payload.get("warming"):
        raise RuntimeError("MoviOdds is warming up; try again shortly")
    return [match for match in payload["matches"] if isinstance(match, dict)]


def _fixture_time(value: object) -> datetime | None:
    if not isinstance(value, str) or len(value) < 16:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo else result.replace(tzinfo=timezone.utc)


def _name(value: object) -> str:
    # The same case and whitespace normalization as the archive event key.
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def _league(value: object) -> str:
    league = _name(value)
    # Flashscore can wrap league names as CATEGORY: League (Country).
    league = league.rsplit(": ", 1)[-1]
    for country in ("czech republic", "czechia", "poland", "ukraine", "world"):
        league = league.removesuffix(f" ({country})")
    return league


def _fixture_identity(league: object, home: object, away: object) -> tuple[str, str, str]:
    first, second = sorted((_name(home), _name(away)))
    return _league(league), first, second


def _moviodds_quotes(
    match: dict[str, Any], names: dict[str, str], now: str, event_key: str
) -> list[dict[str, object]]:
    """Read complete two-way prices from the pre-match full-match grid."""
    group_status = match.get("group_status")
    status = group_status.get(MOVIODDS_MATCH_GROUP) if isinstance(group_status, dict) else None
    if isinstance(status, dict) and status.get("stale"):
        return []
    quotes = match.get("quotes")
    if not isinstance(quotes, list):
        return []

    markets = {"To Win": "match_winner", "Line": "match_game_handicap", "Total": "match_total_points"}
    pairs: dict[tuple[str, str, float | None], list[tuple[str, float | None, float, dict]]] = defaultdict(list)
    for quote in quotes:
        if not isinstance(quote, dict) or str(quote.get("group_id")) != MOVIODDS_MATCH_GROUP:
            continue
        if quote.get("suspended") or str(quote.get("fixture_id")) != str(match["id"]):
            continue
        market = markets.get(str(quote.get("line")))
        price = _as_float(quote.get("odds_dec"))
        if not market or price is None or price <= 1 or isinstance(quote.get("odds_dec"), bool):
            continue
        side = _name(quote.get("side"))
        line = _as_float(quote.get("handicap"))
        if market == "match_total_points":
            if side not in {"over", "under"} or line is None or line <= 0:
                continue
            selection = side
        else:
            if side not in names or (market == "match_game_handicap" and line is None):
                continue
            selection = names[side]
            if market == "match_winner":
                line = None
        pair_line = abs(line) if market == "match_game_handicap" else line
        pairs[market, str(quote.get("market_id") or ""), pair_line].append((selection, line, price, quote))

    rows: list[dict[str, object]] = []
    for (market, _, _), quotes in pairs.items():
        expected = {"over", "under"} if market == "match_total_points" else set(names.values())
        if len(quotes) != 2 or {quote[0] for quote in quotes} != expected:
            continue
        if market == "match_game_handicap" and quotes[0][1] != -quotes[1][1]:
            continue
        for selection, line, price, raw in quotes:
            _append_row(
                rows, event_key, now, "Bet365", market, selection, line, price,
                _american_odds(price), raw, source="moviodds",
            )
    # Multiple provider markets with the same normalized selection are ambiguous.
    counts = Counter(row["snapshot_id"] for row in rows)
    return [row for row in rows if counts[row["snapshot_id"]] == 1]


def normalize_moviodds(
    matches: list[dict[str, Any]], fixtures: list[dict[str, Any]], observed_at: str
) -> tuple[list[dict[str, object]], dict[str, Counter]]:
    """Join the Bet365 board to unique archive fixtures and count available markets."""
    observed = _fixture_time(observed_at)
    if observed is None:
        raise ValueError("MoviOdds requires a valid observation timestamp")
    coverage = {_league(league): Counter() for league in MOVIODDS_LEAGUES}
    fixture_index: dict[tuple[str, str, str], list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    event_key_counts = Counter(row.get("Event Key") for row in fixtures)
    for fixture in fixtures:
        identity = _fixture_identity(fixture.get("Tournament"), fixture.get("Home"), fixture.get("Away"))
        start = _fixture_time(f"{fixture.get('Date')}T{fixture.get('Time')}")
        if identity[0] in coverage and identity[1] and identity[1] != identity[2] and start and start > observed:
            fixture_index[identity].append((start, fixture))

    candidates = []
    fixture_claims: Counter = Counter()
    for match in matches:
        identity = _fixture_identity(match.get("league"), match.get("home"), match.get("away"))
        start = _fixture_time(match.get("kickoff_utc"))
        if (
            identity[0] not in coverage
            or match.get("in_play") is not False
            or not start
            or start <= observed
            or not match.get("id")
            or not identity[1]
            or identity[1] == identity[2]
        ):
            continue
        names = {_name(match[side]): match[side] for side in ("home", "away")}
        quotes = _moviodds_quotes(match, names, observed_at, str(match["id"]))
        stats = coverage[identity[0]]
        stats["fixtures"] += 1
        stats.update({str(row["market"]) for row in quotes})

        eligible = [
            fixture for fixture_start, fixture in fixture_index[identity]
            if abs(start - fixture_start) <= FIXTURE_TIME_TOLERANCE
        ]
        # Even a source fixture with several candidates makes each of them ambiguous.
        fixture_claims.update(fixture.get("Event Key") for fixture in eligible)
        candidates.append((stats, match, eligible))

    rows: list[dict[str, object]] = []
    for stats, match, eligible in candidates:
        if not eligible:
            stats["unmatched"] += 1
            continue
        fixture = eligible[0]
        event_key = fixture.get("Event Key")
        if (
            len(eligible) != 1
            or not event_key
            or event_key_counts[event_key] != 1
            or fixture_claims[event_key] != 1
        ):
            stats["ambiguous"] += 1
            continue
        stats["matched"] += 1
        names = {_name(fixture[side]): fixture[side] for side in ("Home", "Away")}
        rows.extend(_moviodds_quotes(match, names, observed_at, event_key))
    return rows, coverage


def _sync_moviodds(dry_run: bool) -> None:
    key = os.getenv("MOVIODDS_API_KEY", "").strip()
    if not key:
        raise SystemExit("MOVIODDS_API_KEY is not configured")
    fixtures = json.loads(UPCOMING_PATH.read_text(encoding="utf-8"))["fixtures"]
    with requests.Session() as session:
        matches = _moviodds_board(session, key)
    rows, coverage = normalize_moviodds(matches, fixtures, datetime.now(timezone.utc).isoformat())
    for league in MOVIODDS_LEAGUES:
        stats = coverage[_league(league)]
        print(
            f"{league}: {stats['fixtures']} pre-match fixtures, {stats['match_winner']} with winner, "
            f"{stats['match_game_handicap']} with game handicap, {stats['match_total_points']} with total points; "
            f"{stats['matched']} matched, {stats['unmatched']} unmatched, {stats['ambiguous']} ambiguous"
        )
    if dry_run:
        print(f"Dry run: {len(rows)} odds snapshots eligible for archive.")
    elif rows:
        print(f"Archived {append_odds(rows)} new MoviOdds odds snapshots")


def main(dry_run: bool = False) -> None:
    provider = os.getenv("ODDS_SYNC_PROVIDER", "odds-api.io").strip().casefold()
    if provider == "moviodds":
        _sync_moviodds(dry_run)
        return
    if provider != "odds-api.io":
        raise SystemExit("ODDS_SYNC_PROVIDER must be odds-api.io or moviodds")
    if dry_run:
        raise SystemExit("--dry-run requires ODDS_SYNC_PROVIDER=moviodds")


    key = os.getenv("ODDS_API_IO_KEY", "").strip()
    if not key:
        raise SystemExit("ODDS_API_IO_KEY is not configured")

    base_url = (os.getenv("ODDS_API_IO_URL", "").strip() or DEFAULT_API_URL).rstrip("/")
    # Older deployments may set this to the former single /odds endpoint.
    if base_url.endswith("/odds"):
        base_url = base_url[: -len("/odds")]
    bookmakers_setting = os.getenv("ODDS_API_IO_BOOKMAKERS", "").strip()
    # The free API plan allows 100 requests per hour. Leave room for the
    # events and selected-bookmakers calls plus retries, and rotate pages on the four
    # six-hourly scheduled runs so later events are covered too.
    schedule_slot = datetime.now(timezone.utc).hour // 6
    event_offset = schedule_slot * EVENTS_PER_RUN
    budget = RequestBudget()
    observed_at = datetime.now(timezone.utc).isoformat()
    odds_events: list[dict[str, Any]] = []
    try:
        with requests.Session() as session:
            events_payload = _get_json(
                session,
                base_url,
                "/events",
                {
                    "apiKey": key,
                    "sport": "table-tennis",
                    "limit": EVENTS_PER_RUN,
                    "skip": event_offset,
                },
                budget=budget,
            )
            events = _records(events_payload, "events")
            if not events:
                print("No upcoming table-tennis events found; no odds snapshots to archive.")
                return
            print(
                f"Fetched {len(events)} events from offset {event_offset}; "
                f"odds requests capped at {MAX_ODDS_BATCHES_PER_RUN} batches per run."
            )

            if bookmakers_setting:
                bookmakers = [name.strip() for name in bookmakers_setting.split(",") if name.strip()]
            else:
                selected_payload = _get_json(
                    session,
                    base_url,
                    "/bookmakers/selected",
                    {"apiKey": key},
                    budget=budget,
                )
                bookmakers = _selected_bookmakers(selected_payload)
            if not bookmakers:
                message = (
                    "Odds sync skipped: no Odds-API.io bookmakers are selected. "
                    "Set ODDS_API_IO_BOOKMAKERS or select bookmakers for this API key."
                )
                if os.getenv("GITHUB_ACTIONS") == "true":
                    print(f"::warning::{message}")
                else:
                    print(f"Warning: {message}")
                if github_output := os.getenv("GITHUB_OUTPUT"):
                    with open(github_output, "a", encoding="utf-8") as output:
                        output.write("odds_skipped=true\n")
                return

            event_ids = [str(event.get("id")) for event in events if event.get("id") is not None][:EVENTS_PER_RUN]
            for start in range(0, len(event_ids), EVENT_BATCH_SIZE):
                batch = event_ids[start : start + EVENT_BATCH_SIZE]
                odds_payload = _get_json(
                    session,
                    base_url,
                    "/odds/multi",
                    {
                        "apiKey": key,
                        "eventIds": ",".join(batch),
                        "bookmakers": ",".join(bookmakers),
                    },
                    budget=budget,
                )
                odds_events.extend(_records(odds_payload, "multi-odds"))

    except QuotaReached as exc:
        # Return normally so Actions can publish completed batches and run rankings.
        message = " ".join(str(exc).split())
        print(f"Warning: {message}. Remaining odds deferred to the next scheduled run.")
        if os.getenv("GITHUB_ACTIONS") == "true":
            message = message.replace("%", "%25")
            print(f"::warning::{message}. Odds sync incomplete; completed batches will be archived.")

    rows = normalize(odds_events, observed_at)
    inserted = append_odds(rows)
    print(f"Archived {inserted} new odds snapshots from {len(odds_events)} events")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Report MoviOdds coverage without archiving")
    main(dry_run=parser.parse_args().dry_run)
