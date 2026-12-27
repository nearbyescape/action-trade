import numpy as np
import pandas as pd
import pytest

from action_trade import calendars, strategy as st

NONE = pd.DatetimeIndex([], tz="UTC")


def walk(days=60, seed=1, freq="30min", start="2026-06-01"):
    i = pd.date_range(start, periods=days * int(pd.Timedelta("1D") / pd.Timedelta(freq)), freq=freq, tz="UTC")
    r = np.random.default_rng(seed)
    c = 3500 * np.exp(np.cumsum(r.normal(0, .0015, len(i))))
    o = np.r_[c[:1], c[:-1]]
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * (1 + abs(r.normal(0, .0006, len(i)))), low=np.minimum(o, c) * (1 - abs(r.normal(0, .0006, len(i)))), close=c), index=i)


def ny(text): return pd.DatetimeIndex([pd.Timestamp(text, tz=st.NEW_YORK).tz_convert("UTC")])
def why(close, sec, events=NONE): return [k for k, v in st.exclusions(ny(close), sec, events).items() if v[0]]


@pytest.mark.parametrize("day", ["2026-04-03", "2026-07-03", "2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-11-25", "2027-12-24"])
def test_holidays(day): assert day in st.HOLIDAYS


def test_ordinary_days_are_not_holidays(): assert not {"2026-12-28", "2027-01-04", "2027-06-21"} & st.HOLIDAYS


def test_release_times_follow_new_york_clock_changes():
    t = {(n, str(x)[:10]): x for x, n in calendars.events()}
    assert t["CPI inflation", "2027-01-13"].hour == 13 and t["CPI inflation", "2027-07-14"].hour == 12
    assert t["Fed decision", "2027-01-27"].hour == 19
    assert sum(1 for x, n in calendars.events() if x.year == 2027 and "CPI" in n) == 12


def test_open_only_removes_weekend_break_and_holiday():
    d = walk(14, start="2026-06-29")  # includes 3 July, observed Independence Day
    e = st.open_only(d).index.tz_convert(st.NEW_YORK)
    assert not (e.dayofweek == 5).any() and not (e.hour == 17).any()
    assert not (e.strftime("%Y-%m-%d") == "2026-07-03").any()
    assert ((e.dayofweek == 6) & (e.hour >= 18)).any()


def test_exclusions():
    fed = st.event_times([], ["2026-12-09"])
    assert why("2026-06-10 11:00", 3600) == []
    assert "weekend" in why("2026-06-12 15:00", 3600) and why("2026-06-12 14:00", 3600) == []
    assert "weekend" in why("2026-06-14 18:30", 1800) and why("2026-06-14 19:00", 1800) == []
    assert "daily break" in why("2026-06-10 17:00", 3600)
    assert "news" in why("2026-12-09 12:00", 3600, fed) and "news" in why("2026-12-09 15:00", 3600, fed)
    assert why("2026-12-09 11:00", 3600, fed) == [] and "news" in why("2026-12-09 11:00", 14400, fed)
    assert "holiday" in why("2026-11-26 11:00", 3600)


def test_every_trade_is_one_to_two_and_never_overlaps():
    d = walk(300)
    for tf in ("30m", "1h", "4h"):
        t = st.simulate(st.open_only(d), d, tf, 0, NONE)
        t = t[t["result"].isin(["win", "loss", "open"])]
        assert len(t) > 5
        assert np.allclose((t["target"] - t["entry"]) / (t["entry"] - t["stop"]), 2)
        closed = t[t["result"] != "open"]
        assert (t["entry_time"].values[1:] > closed["exit_time"].values[:len(t) - 1]).all()
        assert np.allclose(closed.loc[closed["result"] == "win", "net_R"], 2) and (closed.loc[closed["result"] == "loss", "net_R"] <= -1 + 1e-9).all()


def test_stop_counts_first_when_one_candle_hits_both():
    d = walk(120)
    t = st.simulate(d, d, "1h", 0, NONE, exclude=False)
    win = t[t["result"] == "win"].iloc[0]
    wild = d.copy(); wild.loc[win["exit_time"], ["low", "high"]] = [1, 1e6]
    assert st.simulate(d, wild, "1h", 0, NONE, exclude=False).query("entry_time == @win.entry_time")["result"].iloc[0] == "loss"


def test_costs_lower_every_result():
    d = walk(120); a, b = (st.simulate(d, d, "1h", c, NONE, exclude=False).query("result in ['win', 'loss']") for c in (0, 5))
    assert (b["net_R"].values < a["net_R"].values).all()


def test_signals_do_not_change_when_later_candles_arrive():
    d = walk(90); base = st.open_only(d)
    full = st.simulate(base, d, "1h", 1, NONE)
    keep = ["signal_time", "side", "stop", "target"]
    for cut in d.index[1500::317]:
        x = d[d.index < cut]
        part = st.simulate(st.open_only(x), x, "1h", 1, NONE).query("result != 'pending'")
        pd.testing.assert_frame_equal(part[keep], full.head(len(part))[keep])
        assert len(full[full["entry_time"] < cut]) == len(part)


def test_second_trades_never_change_the_first_ones():
    d = walk(300); base = st.open_only(d); taken = ["win", "loss", "open"]
    one, two = (st.simulate(base, d, "1h", 1, NONE, second=k) for k in (False, True))
    main, extra = two[~two["extra"].astype(bool)], two[two["extra"].astype(bool)]
    a, b = one[one["result"].isin(taken)], main[main["result"].isin(taken)]
    pd.testing.assert_frame_equal(a.drop(columns="extra").reset_index(drop=True), b.drop(columns="extra").reset_index(drop=True))
    assert len(extra) > 5 and set(extra["result"]) <= set(taken)
    x = extra[extra["result"] != "open"]
    assert (extra["entry_time"].values[1:] > x["exit_time"].values[:len(extra) - 1]).all()  # at most one extra at a time
    for t in extra["entry_time"]: assert ((b["entry_time"] < t) & ~(b["exit_time"] < t)).any()  # only while a main trade runs


def test_swings_are_confirmed_extremes():
    d = walk(20); found = st.swings(d); at = {t: i for i, t in enumerate(d.index)}
    assert len(found) > 20
    for t, s, p in found:
        i = at[t]; w = d.iloc[i - st.SWING:i + st.SWING + 1]
        assert len(w) == 7 and p == (w["high"].max() if s > 0 else w["low"].min())
