#!/usr/bin/env python3
"""Собирает weather.json (погода Буэнос-Айреса) из одного источника — реанализа ERA5.

ERA5 (Copernicus / ECMWF) через архивный API Open-Meteo, точка Observatorio Central.
Один и тот же расчёт для всех лет, без дыр, поэтому годы можно честно сравнивать.
Каждый запуск заново скачивает весь период: так подхватываются уточнения
последних дней (ERA5 публикуется с задержкой около 5 дней).

Формат строки: [дата, макс °C, мин °C, осадки мм, null].
Только стандартная библиотека Python.
"""
import datetime as dt, json, pathlib, sys, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "weather.json"
META = HERE / "weather_meta.json"
FIRST = "2022-01-01"
LAT, LON = -34.5875, -58.4839  # Observatorio Central (Villa Ortúzar)
TZ = "America/Argentina/Buenos_Aires"
UA = {"User-Agent": "ba-weather-updater (github actions)"}


def num(v):
    return None if v is None else round(float(v), 1)


def main():
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    end = (today - dt.timedelta(days=1)).isoformat()
    url = ("https://archive-api.open-meteo.com/v1/archive"
           f"?latitude={LAT}&longitude={LON}&timezone={TZ}&models=era5"
           f"&start_date={FIRST}&end_date={end}"
           "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read())["daily"]

    rows = []
    for i, day in enumerate(d["time"]):
        tx, tn, p = (num(d["temperature_2m_max"][i]), num(d["temperature_2m_min"][i]),
                     num(d["precipitation_sum"][i]))
        if tx is not None and tn is not None:
            rows.append([day, tx, tn, p, None])
    if len(rows) < 365:
        sys.exit(f"ERA5 вернул слишком мало дней ({len(rows)}), файл не трогаю")

    DATA.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
    META.write_text(json.dumps({
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "last_day": rows[-1][0],
        "source": "era5",
        "model_days": [],
    }, ensure_ascii=False, indent=1))
    print(f"ERA5: {len(rows)} дней, {rows[0][0]} — {rows[-1][0]}")


if __name__ == "__main__":
    main()
