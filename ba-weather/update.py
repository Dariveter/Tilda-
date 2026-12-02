#!/usr/bin/env python3
"""Дописывает свежие дни в weather.json (погода Буэнос-Айреса).

Формат строки: [дата, макс °C, мин °C, осадки мм, солнце ч (не используется)].
Источники по порядку:
  1. Meteostat, станция 87585 — Buenos Aires Observatorio (наблюдения станции).
  2. Open-Meteo (модель) — только для последних дней, которых ещё нет в Meteostat.
     Такие дни помечаются в weather_meta.json и перезаписываются,
     когда для них появятся данные станции.
Только стандартная библиотека Python.
"""
import csv, datetime as dt, gzip, io, json, pathlib, sys, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "weather.json"
META = HERE / "weather_meta.json"
STATION = "87585"
LAT, LON = -34.5875, -58.4839  # Observatorio Central (Villa Ortúzar)
TZ = "America/Argentina/Buenos_Aires"
UA = {"User-Agent": "ba-weather-updater (github actions)"}


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def num(v):
    try:
        return round(float(v), 1) if v not in ("", None) else None
    except ValueError:
        return None


def meteostat(years):
    """{дата: (tx, tn, p)} из Meteostat; пробует новый и старый адрес выгрузки."""
    out = {}
    # новый формат: по году, с заголовком (year,month,day,...,tmin,tmax,...,prcp)
    for y in years:
        try:
            raw = gzip.decompress(get(f"https://data.meteostat.net/daily/{y}/{STATION}.csv.gz"))
            for row in csv.DictReader(io.StringIO(raw.decode())):
                d = f"{int(row['year']):04d}-{int(row['month']):02d}-{int(row['day']):02d}"
                out[d] = (num(row.get("tmax")), num(row.get("tmin")), num(row.get("prcp")))
            print(f"meteostat (data.meteostat.net) {y}: ok")
        except Exception as e:
            print(f"meteostat (data.meteostat.net) {y}: {e}")
    if out:
        return out
    # старый формат: один файл, без заголовка: date,tavg,tmin,tmax,prcp,...
    try:
        raw = gzip.decompress(get(f"https://bulk.meteostat.net/v2/daily/{STATION}.csv.gz"))
        for row in csv.reader(io.StringIO(raw.decode())):
            if row and row[0][:4].isdigit() and int(row[0][:4]) in years:
                out[row[0]] = (num(row[3]), num(row[2]), num(row[4]))
        print("meteostat (bulk.meteostat.net): ok")
    except Exception as e:
        print(f"meteostat (bulk.meteostat.net): {e}")
    return out


def open_meteo(start, end):
    """{дата: (tx, tn, p)} из Open-Meteo: архив + прогнозный API за прошедшие дни."""
    out = {}
    q = (f"latitude={LAT}&longitude={LON}&timezone={TZ}"
         "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum")
    urls = [
        f"https://archive-api.open-meteo.com/v1/archive?{q}&start_date={start}&end_date={end}",
        f"https://api.open-meteo.com/v1/forecast?{q}&past_days=14&forecast_days=1",
    ]
    for url in urls:
        try:
            d = json.loads(get(url))["daily"]
            for i, day in enumerate(d["time"]):
                v = (num(d["temperature_2m_max"][i]), num(d["temperature_2m_min"][i]),
                     num(d["precipitation_sum"][i]))
                if start <= day <= end and v[0] is not None and v[1] is not None:
                    out.setdefault(day, v)
            print(f"open-meteo: ok ({url.split('/v1/')[1].split('?')[0]})")
        except Exception as e:
            print(f"open-meteo: {e}")
    return out


def main():
    rows = json.loads(DATA.read_text())
    meta = json.loads(META.read_text()) if META.exists() else {"model_days": []}
    model_days = set(meta.get("model_days", []))
    by_date = {r[0]: r for r in rows}

    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    yesterday = (today - dt.timedelta(days=1)).isoformat()
    last = max(by_date)
    years = sorted({int(last[:4]), today.year - (1 if today.month == 1 else 0), today.year})

    station = meteostat(years)
    changed = 0

    # 1) данные станции: новые дни, дни с моделью и пропуски в текущем/прошлом году
    for d, (tx, tn, p) in sorted(station.items()):
        if d > yesterday or tx is None or tn is None:
            continue
        r = by_date.get(d)
        if r is None or d in model_days:
            by_date[d] = [d, tx, tn, p, None]
            model_days.discard(d)
            changed += 1
        elif r[3] is None and p is not None and int(d[:4]) >= int(last[:4]) - 1:
            r[3] = p
            changed += 1

    # 2) модель — только для хвоста, которого у станции пока нет
    last = max(by_date)
    if last < yesterday:
        start = (dt.date.fromisoformat(last) + dt.timedelta(days=1)).isoformat()
        for d, (tx, tn, p) in sorted(open_meteo(start, yesterday).items()):
            if d not in by_date:
                by_date[d] = [d, tx, tn, p, None]
                model_days.add(d)
                changed += 1

    # непрерывность: без дыр между последней датой станции и моделью
    out = [by_date[d] for d in sorted(by_date)]
    DATA.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    META.write_text(json.dumps({
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "last_day": out[-1][0],
        "model_days": sorted(model_days),
    }, ensure_ascii=False, indent=1))
    print(f"изменено дней: {changed}; последний день: {out[-1][0]}; дней по модели: {len(model_days)}")


if __name__ == "__main__":
    sys.exit(main())
