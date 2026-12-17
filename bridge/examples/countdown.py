"""Example integration: days until dates that matter to you, as a section in Briefing.

Copy it to bridge/data/integrations/ and change the dates."""
from datetime import date

DATES = {"New Year": (1, 1), "Midsummer": (6, 21)}      # name: (month, day)


def briefing():
    today, lines = date.today(), []
    for name, (month, day) in DATES.items():
        when = date(today.year, month, day)
        if when < today:
            when = date(today.year + 1, month, day)
        lines.append(f"{name}: {(when - today).days} days")
    return "Counting down", lines
