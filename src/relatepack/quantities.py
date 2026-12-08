"""Find numbers with units, and dates, in text, so that "1 hour" and "3600s" compare as equal."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from fractions import Fraction
from typing import Any

_TIME = {
    "ms msec millisecond milliseconds": Fraction(1, 1000),
    "s sec secs second seconds": Fraction(1),
    "m min mins minute minutes": Fraction(60),
    "h hr hrs hour hours": Fraction(3600),
    "d day days": Fraction(86400),
}
_SIZE = {"byte bytes": 1, "kb": 10**3, "mb": 10**6, "gb": 10**9, "tb": 10**12}
_SIZE |= {"kib": 2**10, "mib": 2**20, "gib": 2**30}
_OTHER = {"% percent pct": Fraction(1)}
UNITS = {
    name: (kind, Fraction(factor))
    for kind, table in (("time", _TIME), ("size", _SIZE), ("percent", _OTHER))
    for names, factor in table.items()
    for name in names.split()
}
_WORDS = dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(1, 11),
    )
)
_UNIT = "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True))
_QUANTITY = re.compile(
    rf"(?<![\w.,-])(?:(?P<number>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    rf"(?:\s*-?(?P<unit>{_UNIT})(?!\w))?|(?P<word>{'|'.join(_WORDS)})\s+(?P<word_unit>{_UNIT})(?!\w))"
    r"(?![\w]|[.,]\d)",
    re.IGNORECASE,
)
BLANK = "\0"
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = (
    r"(?P<{}>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DATE = re.compile(
    r"(?<![\w-])(?:(?P<iso>\d{4}-\d{2}-\d{2})(?P<clock>[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
    r"(?:Z|[+-]\d{2}:\d{2})?)?"
    rf"|{_MONTH.format('m1')}\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y1>\d{{4}}))?"
    rf"|(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH.format('m2')}(?:,?\s+(?P<y2>\d{{4}}))?)(?!\w)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Quantity:
    """A number. `size` is in the base unit of its kind; without a unit, kind is None."""

    number: Fraction  # as written
    size: Fraction
    kind: str | None = None
    start: int = 0
    end: int = 0
    text: str = ""

    def same(self, known: "Quantity") -> bool:
        """Return True if this quantity states the known one. It may leave out the unit."""
        if self.kind is None:
            return self.number == known.number
        return self.kind == known.kind and self.size == known.size


@dataclass(frozen=True)
class Day:
    """A date as written; the year and the time may be missing."""

    month: int
    day: int
    year: int | None = None
    moment: datetime | None = None
    start: int = 0
    end: int = 0
    text: str = ""

    def same(self, when: tuple[datetime, datetime]) -> bool:
        """Return True if it agrees with a time from time_order.parse_time."""
        first = when[0].astimezone(UTC)
        if self.moment:
            return when[0] <= self.moment <= when[1] or when[0] == self.moment
        return (self.month, self.day) == (first.month, first.day) and self.year in (
            None,
            first.year,
        )


def find_quantities(text: str) -> list[Quantity]:
    found = []
    for m in _QUANTITY.finditer(text):
        number = (
            Fraction(m["number"].replace(",", "")) if m["number"] else _WORDS[m["word"].lower()]
        )
        kind, factor = UNITS.get((m["unit"] or m["word_unit"] or "").lower(), (None, Fraction(1)))
        found.append(Quantity(Fraction(number), number * factor, kind, m.start(), m.end(), m[0]))
    return found


def find_days(text: str) -> list[Day]:
    """Return the dates in the text. Something like 2026-13-40 is not a date and is skipped."""
    found = []
    for m in _DATE.finditer(text):
        try:
            if m["iso"]:
                day, moment = date.fromisoformat(m["iso"]), None
                if m["clock"]:
                    moment = datetime.fromisoformat(m[0])
                    moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
                    day = moment.astimezone(UTC).date()
                parts = (day.month, day.day, day.year, moment)
            else:
                month = _MONTHS.index((m["m1"] or m["m2"])[:3].lower()) + 1
                year = m["y1"] or m["y2"]
                number = int(m["d1"] or m["d2"])
                date(int(year or 2000), month, number)  # ValueError for 31 February
                parts = (month, number, int(year) if year else None, None)
        except ValueError:
            continue
        found.append(Day(*parts, m.start(), m.end(), m[0]))
    return found


def blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """Blank out parts of the text, so that other positions stay the same.

    The filler is not a space: "resolved INC-88 by" must not turn into "resolved by".
    """
    for start, end in spans:
        text = text[:start] + BLANK * (end - start) + text[end:]
    return text


def property_quantities(key: str, value: Any) -> list[Quantity]:
    """Return the quantities in a property. A key such as timeout_ms gives a bare number its unit."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        kind, factor = UNITS.get(key.lower().rpartition("_")[2], (None, Fraction(1)))
        number = Fraction(str(value))
        return [Quantity(number, number * factor, kind if "_" in key else None, text=str(value))]
    if isinstance(value, list):
        return [q for item in value for q in property_quantities(key, item)]
    if isinstance(value, str):
        return find_quantities(blank(value, [(d.start, d.end) for d in find_days(value)]))
    return []
