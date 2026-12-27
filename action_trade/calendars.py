"""Scheduled news that blocks signals. Dates come from calendar.json; holidays are computed in strategy.py."""
import datetime as dt
import json
import pathlib

import pandas as pd

from .strategy import HOLIDAYS, NEW_YORK, nth

DATA = json.loads(pathlib.Path(__file__).with_name("calendar.json").read_text())


def events():
    """[(utc time, name)] for every scheduled release."""
    day = {}
    def add(d, name): day.setdefault((d, "08:30"), []).append(name)
    for d in DATA["gdp_pce"]: add(d, "GDP / PCE inflation")
    for d in DATA["cpi"]: add(d, "CPI inflation")
    for d in DATA["jobs"]: add(d, "US jobs report")
    # Before exact dates begin, block the usual days: jobs on the first Friday, CPI between the 10th and 15th.
    for y in range(2020, int(DATA["exact_from"][:4])):
        for m in range(1, 13):
            f = nth(y, m, 4, 1)
            add(str(f), "US jobs report")
            if str(f) in HOLIDAYS: add(str(f - dt.timedelta(1)), "US jobs report")
            for k in range(10, 16): add(str(dt.date(y, m, k)), "Usual CPI day")
    for d in DATA["fed"]: day.setdefault((d, "14:00"), []).append("Fed decision")
    rows = [(pd.Timestamp(f"{d} {t}").tz_localize(NEW_YORK).tz_convert("UTC"), " + ".join(dict.fromkeys(names))) for (d, t), names in day.items()]
    return sorted(rows)


def coverage_end():
    return pd.Timestamp(DATA["covered_until"], tz="UTC")
