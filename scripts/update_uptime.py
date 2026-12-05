"""Rewrite the uptime line in README.md between the UPTIME markers."""
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BIRTH = date(1996, 10, 4)
README = Path(__file__).resolve().parent.parent / "README.md"


def uptime(today: date) -> str:
    years = today.year - BIRTH.year
    months = today.month - BIRTH.month
    days = today.day - BIRTH.day
    if days < 0:
        months -= 1
        # days in the month before `today`
        prev = date(today.year, today.month, 1).toordinal() - 1
        days += date.fromordinal(prev).day
    if months < 0:
        years -= 1
        months += 12
    unit = lambda n, s: f"{n} {s}{'' if n == 1 else 's'}"
    return f"{unit(years, 'year')}, {unit(months, 'month')}, {unit(days, 'day')}"


today = datetime.now(ZoneInfo("Europe/Stockholm")).date()
line = f'\n```python\nUptime: "{uptime(today)}"\n```\n'
text = README.read_text()
new = re.sub(
    r"(<!-- UPTIME:START -->).*?(<!-- UPTIME:END -->)",
    lambda m: f"{m.group(1)}{line}{m.group(2)}",
    text,
    flags=re.S,
)
if new != text:
    README.write_text(new)
print(line)
