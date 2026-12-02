#!/usr/bin/env python3
"""Пересборка weather.json из одного источника — станции 87585 (Observatorio Central) через Meteostat.

  python ba-weather/rebuild.py          — только отчёт: покрытие по месяцам, источники, расхождения
  python ba-weather/rebuild.py --apply  — то же + перезаписать weather.json данными станции

Только стандартная библиотека Python.
"""
import collections, csv, datetime as dt, gzip, io, json, pathlib, sys, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "weather.json"
META = HERE / "weather_meta.json"
STATION = "87585"
FIRST_YEAR = 2022
UA = {"User-Agent": "ba-weather-rebuild (github actions)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        return r.read()


def num(v):
    try:
        return round(float(v), 1) if v not in ("", None) else None
    except ValueError:
        return None


def main(apply):
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    yesterday = today - dt.timedelta(days=1)
    station, sources = {}, collections.Counter()
    for y in range(FIRST_YEAR, today.year + 1):
        raw = gzip.decompress(get(f"https://data.meteostat.net/daily/{y}/{STATION}.csv.gz")).decode()
        rd = csv.DictReader(io.StringIO(raw))
        if y == FIRST_YEAR:
            print("колонки Meteostat:", ",".join(rd.fieldnames))
        src_cols = [c for c in rd.fieldnames if "source" in c or "flag" in c]
        for row in rd:
            d = dt.date(int(row["year"]), int(row["month"]), int(row["day"]))
            if d > yesterday:
                continue
            station[d.isoformat()] = (num(row.get("tmax")), num(row.get("tmin")), num(row.get("prcp")))
            for c in src_cols:
                if c.startswith(("tmax", "prcp")):
                    sources[(row["year"], c.split("_")[0], row[c] or "—")] += 1
    print("источники по годам (год, поле, источник: дней):")
    for k in sorted(sources):
        print("  ", *k, sources[k])

    # покрытие по месяцам
    print("\nпокрытие станции (дней с макс+мин / дней в месяце; осадки):")
    gaps = 0
    d = dt.date(FIRST_YEAR, 1, 1)
    per = collections.defaultdict(lambda: [0, 0, 0])
    while d <= yesterday:
        k = d.strftime("%Y-%m")
        per[k][1] += 1
        v = station.get(d.isoformat())
        if v and v[0] is not None and v[1] is not None:
            per[k][0] += 1
        else:
            gaps += 1
        if v and v[2] is not None:
            per[k][2] += 1
        d += dt.timedelta(days=1)
    for k, (ok, n, p) in sorted(per.items()):
        mark = "" if ok == n else "  <-- пропуски"
        print(f"  {k}: {ok:2d}/{n:2d}; осадки {p:2d}{mark}")
    print(f"всего дней без температуры: {gaps}")

    # сравнение с текущим файлом
    old = {r[0]: r for r in json.loads(DATA.read_text())}
    diff = collections.defaultdict(lambda: [0, 0.0, 0.0, 0])
    for day, (tx, tn, p) in station.items():
        r = old.get(day)
        if not r or tx is None or tn is None or r[1] is None or r[2] is None:
            continue
        s = diff[day[:4]]
        s[0] += 1; s[1] += tx - r[1]; s[2] += tn - r[2]
        if abs(tx - r[1]) > 0.5 or abs(tn - r[2]) > 0.5:
            s[3] += 1
    print("\nстанция минус текущий файл (средняя разница):")
    for y, (n, dx, dn, big) in sorted(diff.items()):
        print(f"  {y}: дней {n}, макс {dx / n:+.2f}°, мин {dn / n:+.2f}°, дней с расхождением >0,5°: {big}")

    if apply:
        rows = [[day, tx, tn, p, None] for day, (tx, tn, p) in sorted(station.items())
                if tx is not None and tn is not None]
        DATA.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
        META.write_text(json.dumps({
            "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "last_day": rows[-1][0],
            "source": "meteostat-87585",
            "model_days": [],
        }, ensure_ascii=False, indent=1))
        print(f"\nweather.json перезаписан: {len(rows)} дней, {rows[0][0]} — {rows[-1][0]}")


if __name__ == "__main__":
    main("--apply" in sys.argv)
