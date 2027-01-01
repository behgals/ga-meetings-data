#!/usr/bin/env python3
"""Apply corrections.json to meetings_final.json without changing its format."""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

ROOT = os.path.dirname(os.path.abspath(__file__))
MEETINGS_PATH = os.path.join(ROOT, "meetings_final.json")
CORRECTIONS_PATH = os.path.join(ROOT, "corrections.json")

DAY_ABBR = {
    "monday": "Mon",
    "tuesday": "Tue",
    "wednesday": "Wed",
    "thursday": "Thu",
    "friday": "Fri",
    "saturday": "Sat",
    "sunday": "Sun",
    "mon": "Mon",
    "tue": "Tue",
    "wed": "Wed",
    "thu": "Thu",
    "fri": "Fri",
    "sat": "Sat",
    "sun": "Sun",
}

ZERO_WIDTH_RE = re.compile("[\u200b\u200c\u200d\ufeff]")

# Word-boundary spelling fixes for notes and address fields. URLs are left alone.
# Each pair is (wrong, right); replacement keeps the original capitalization.
SPELLING_FIXES = [
    ("stiars", "stairs"),
    ("uptairs", "upstairs"),
    ("minitries", "ministries"),
    ("candelight", "candlelight"),
    ("decature", "Decatur"),
    ("weseley", "Wesley"),
    ("vinyard", "vineyard"),
    ("baracuda", "Barracuda"),
    ("pavillion", "pavilion"),
    ("lakwood", "Lakewood"),
    ("Frankin Street", "Franklin Street"),
    ("Meetst", "Meets"),
    ("ahll", "hall"),
    ("acessed", "accessed"),
    ("Rocklan", "Rockland"),
    ("El Tover", "El Tovar"),
]

# Longest phrases first so shorter fragments do not eat a longer note.
COVID_PHRASES = [
    "Since it's in clubhouse-masks are required",
    "Since it’s in clubhouse-masks are required",
    "Church requires masks and social distancing inside",
    "Face masks and social distancing to be observed",
    "masks are required along with social distancing",
    "Masks are required for those unvaccinated",
    "Masks are optional with social distancing",
    "Masks & social distancing required",
    "Masks and social distancing required",
    "social distancing & masks required",
    "social distancing and masks required",
    "however, masks are required to enter",
    "Masks are required by the church",
    "social distancing rules apply",
    "COVID 19 precautions in place",
    "COVID-19 precautions in place",
    "location recommends masks",
    "location requires masks",
    "Church requires masks",
    "masks will be optional",
    "masks are optional",
    "masks are required",
    "limit of 10 people",
    "masks required",
]


def log(message: str) -> None:
    print(message, flush=True)


def detect_format(raw: str) -> dict[str, Any]:
    trailing_newline = raw.endswith("\n")
    body = raw[:-1] if trailing_newline else raw
    if "\n" not in body:
        compact = '": "' not in body[:80] and '","' in body[:80]
        return {
            "indent": None,
            "separators": (",", ":") if compact or '","' in body[:120] else (", ", ": "),
            "trailing_newline": trailing_newline,
        }
    indent = 2
    for line in body.splitlines()[1:6]:
        stripped = line.lstrip(" ")
        if stripped and line.startswith(" "):
            indent = len(line) - len(stripped)
            break
    return {"indent": indent, "separators": None, "trailing_newline": trailing_newline}


def dump_meetings(meetings: list[dict[str, Any]], fmt: dict[str, Any]) -> str:
    text = json.dumps(
        meetings,
        ensure_ascii=False,
        indent=fmt["indent"],
        separators=fmt["separators"],
    )
    if fmt["trailing_newline"]:
        text += "\n"
    return text


def normalize_day(value: Any) -> str:
    text = str(value or "").strip().lower()
    return DAY_ABBR.get(text, str(value or "").strip())


def meeting_day(meeting: dict[str, Any]) -> str:
    if meeting.get("day"):
        return normalize_day(meeting.get("day"))
    name = str(meeting.get("name") or "")
    for full, abbr in DAY_ABBR.items():
        if len(full) > 3 and full in name.lower():
            return abbr
    return ""


def rule_id(rule: dict[str, Any], index: int) -> str:
    return str(rule.get("id") or f"rule-{index + 1}")


def match_meetings(meetings: list[dict[str, Any]], match: dict[str, Any]) -> list[int]:
    url = str(match.get("url") or "").strip()
    if url:
        hits = [i for i, meeting in enumerate(meetings) if str(meeting.get("url") or "") == url]
        if hits:
            return hits

    name = str(match.get("name") or "").strip()
    day = normalize_day(match.get("day"))
    address = match.get("address")
    city = match.get("city")
    if not name or not day:
        return []

    hits = []
    for i, meeting in enumerate(meetings):
        if str(meeting.get("name") or "").strip() != name:
            continue
        if meeting_day(meeting) != day:
            continue
        address_ok = address is None or str(meeting.get("address") or "") == str(address)
        city_ok = city is None or str(meeting.get("city") or "") == str(city)
        if address is not None and city is not None:
            if not (address_ok or city_ok):
                continue
        elif not (address_ok and city_ok):
            continue
        hits.append(i)
    return hits


def tidy_extra(text: str) -> str:
    cleaned = text
    previous = None
    while previous != cleaned:
        previous = cleaned
        cleaned = re.sub(r"[ \t]+", " ", cleaned)
        cleaned = re.sub(r"\s*;\s*;+", "; ", cleaned)
        cleaned = re.sub(r";\s*,", ";", cleaned)
        cleaned = re.sub(r",\s*;", ";", cleaned)
        cleaned = re.sub(r"\.\s*;", ".", cleaned)
        cleaned = re.sub(r",\s*\.", ".", cleaned)
        cleaned = re.sub(r"\.{2,}", ".", cleaned)
        cleaned = re.sub(r"\s+([,.;])", r"\1", cleaned)
        cleaned = re.sub(r"([,;])(?=[^\s,.;])", r"\1 ", cleaned)
        cleaned = re.sub(r"(?<!\d)\.(?=[^\s.\d])", ". ", cleaned)
        cleaned = cleaned.strip(" \t,;")
        cleaned = re.sub(r"^(?:[,;]\s*)+", "", cleaned)
        cleaned = re.sub(r"(?:[,;]\s*)+$", "", cleaned)
        cleaned = cleaned.strip()
    return cleaned


def strip_zero_width(value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return value
    return ZERO_WIDTH_RE.sub("", value)


def preserve_case(original: str, replacement: str) -> str:
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper():
        parts = replacement.split(" ")
        return " ".join(part[:1].upper() + part[1:] if part else part for part in parts)
    return replacement.lower()


def apply_spelling(value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return value
    text = value
    for wrong, right in SPELLING_FIXES:
        pattern = re.compile(rf"\b{re.escape(wrong)}\b", re.IGNORECASE)

        def repl(match: re.Match[str], replacement: str = right) -> str:
            return preserve_case(match.group(0), replacement)

        text = pattern.sub(repl, text)
    return text


def clean_meeting_strings(meeting: dict[str, Any]) -> list[str]:
    changed: list[str] = []
    for field, value in list(meeting.items()):
        if not isinstance(value, str):
            continue
        cleaned = strip_zero_width(value)
        if field != "url":
            cleaned = apply_spelling(cleaned)
        if cleaned != value:
            meeting[field] = cleaned
            changed.append(field)
    return changed


def clean_covid_extra(extra: Any) -> Any:
    if not isinstance(extra, str) or not extra:
        return extra

    text = extra
    for phrase in sorted(COVID_PHRASES, key=len, reverse=True):
        text = re.sub(re.escape(phrase), "", text, flags=re.IGNORECASE)

    # Standalone clause only, so nearby words stay put.
    text = re.sub(
        r"(?:(?<=^)|(?<=[;,.]))\s*social distancing\s*(?=$|[;,.])",
        "",
        text,
        flags=re.IGNORECASE,
    )
    if text == extra:
        return extra
    return tidy_extra(text)


def apply_rules(meetings: list[dict[str, Any]], rules: list[Any]) -> tuple[list[dict[str, Any]], list[str]]:
    report: list[str] = []
    drop_indexes: set[int] = set()

    for index, rule in enumerate(rules):
        rid = rule_id(rule if isinstance(rule, dict) else {}, index)
        try:
            if not isinstance(rule, dict):
                report.append(f"SKIP {rid}: rule is not an object")
                log(f"corrections: skip {rid}: rule is not an object")
                continue

            action = str(rule.get("action") or "").strip().lower()
            match = rule.get("match") if isinstance(rule.get("match"), dict) else {}
            if action not in {"drop", "set"}:
                report.append(f"SKIP {rid}: unknown action {action!r}")
                log(f"corrections: skip {rid}: unknown action {action!r}")
                continue
            if not match:
                report.append(f"SKIP {rid}: missing match")
                log(f"corrections: skip {rid}: missing match")
                continue

            hits = match_meetings(meetings, match)
            if not hits:
                report.append(f"SKIP {rid}: no match")
                log(f"corrections: skip {rid}: no match")
                continue

            if action == "drop":
                drop_indexes.update(hits)
                report.append(f"APPLY {rid}: drop {len(hits)} meeting(s)")
                log(f"corrections: apply {rid}: drop {len(hits)} meeting(s)")
                continue

            fields = rule.get("set") if isinstance(rule.get("set"), dict) else {}
            if not fields:
                report.append(f"SKIP {rid}: set action has no fields")
                log(f"corrections: skip {rid}: set action has no fields")
                continue

            for hit in hits:
                meeting = meetings[hit]
                changed = []
                for field, value in fields.items():
                    if meeting.get(field) != value:
                        meeting[field] = value
                        changed.append(field)
                if changed:
                    report.append(f"APPLY {rid}: set {', '.join(changed)} on {meeting.get('name')}")
                    log(f"corrections: apply {rid}: set {', '.join(changed)} on {meeting.get('name')}")
                else:
                    report.append(f"APPLY {rid}: already set on {meeting.get('name')}")
                    log(f"corrections: apply {rid}: already set on {meeting.get('name')}")
        except Exception as exc:  # never let one bad rule stop the rest
            report.append(f"SKIP {rid}: {type(exc).__name__}: {exc}")
            log(f"corrections: skip {rid}: {type(exc).__name__}: {exc}")

    if drop_indexes:
        meetings = [meeting for i, meeting in enumerate(meetings) if i not in drop_indexes]
    return meetings, report


def clean_extras(meetings: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    changed = []
    for meeting in meetings:
        before = meeting.get("extra")
        after = clean_covid_extra(before)
        if after != before:
            meeting["extra"] = after
            changed.append((str(meeting.get("name") or ""), str(before), str(after)))
            log(f"corrections: cleaned extra for {meeting.get('name')}")
    return changed


def load_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def clean_all_meetings(meetings: list[dict[str, Any]]) -> None:
    for meeting in meetings:
        changed = clean_meeting_strings(meeting)
        if changed:
            log(f"corrections: cleaned {', '.join(changed)} on {meeting.get('name')}")


def apply_to_meetings(meetings: list[dict[str, Any]], rules: list[Any] | None = None) -> list[dict[str, Any]]:
    if rules is None:
        try:
            loaded = load_json(CORRECTIONS_PATH)
            rules = loaded if isinstance(loaded, list) else []
            if not isinstance(loaded, list):
                log("corrections: corrections.json is not a list; skipping rules")
        except FileNotFoundError:
            log("corrections: corrections.json not found; skipping rules")
            rules = []
        except Exception as exc:
            log(f"corrections: could not read corrections.json ({type(exc).__name__}: {exc}); skipping rules")
            rules = []
    clean_all_meetings(meetings)
    meetings, _ = apply_rules(meetings, rules)
    clean_all_meetings(meetings)
    clean_extras(meetings)
    return meetings


def main() -> int:
    try:
        raw = open(MEETINGS_PATH, encoding="utf-8").read()
        meetings = json.loads(raw)
        if not isinstance(meetings, list):
            log("corrections: meetings_final.json is not a list; leaving it unchanged")
            return 0
        fmt = detect_format(raw)
        corrected = apply_to_meetings(meetings)
        dumped = dump_meetings(corrected, fmt)
        if dumped != raw:
            with open(MEETINGS_PATH, "w", encoding="utf-8") as handle:
                handle.write(dumped)
            log(f"corrections: wrote {len(corrected)} meetings")
        else:
            log(f"corrections: no file changes; {len(corrected)} meetings")
        return 0
    except Exception as exc:
        log(f"corrections: failed safely ({type(exc).__name__}: {exc})")
        return 0


if __name__ == "__main__":
    sys.exit(main())
