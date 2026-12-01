"""Simple physics model of the demo site (SPEC §6.1).

Deterministic given the seed. No external solar library: sun position from the
standard declination / equation-of-time formulas, clear-sky GHI from Haurwitz.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

import config

UTC_OFFSET_H = 3  # Israel summer time (IDT) for the whole data period
TEMP_COEFF = 0.0035  # power loss per °C above 25°C
INVERTER_EFF = 0.98

# --- Soiling (calibrated: loss since 14.6 crosses the cleaning cost ~10 days after 12.7)
SOILING_RATE_PER_DAY = 0.00043
DUST_STORM_DROP = 0.004
CLEANING_DATES = ["2026-05-10", "2026-06-14"]
DUST_STORM_DATE = "2026-06-28"
LAST_RAIN_DATE = "2026-04-09"

# --- Degradation (per year). Model B degrades faster than its datasheet in reality.
DEGRADATION_SPEC = {"A": 0.005, "B": 0.005}
DEGRADATION_ACTUAL = {"A": 0.005, "B": 0.020}
INSTALL_DATES = {"A": "2022-06-01", "B": "2023-06-01"}

# --- Weather anomalies
HEAT_WAVE = {"2026-07-14": 42.0, "2026-07-15": 43.0, "2026-07-16": 43.0, "2026-07-17": 41.5}
EARLY_JULY_EXTRA_HEAT_C = 1.5          # 1–11.7 hotter than a typical year
EARLY_JULY_HAZE = (0.985, 1.0)       # light haze factor range, 1–11.7
TYPICAL_CLEARNESS = {4: 0.94, 5: 0.97, 6: 0.995, 7: 0.995}  # what the plan assumes


def timestamps(start: str = config.DATA_START, end: str = config.DATA_END) -> pd.DatetimeIndex:
    """15-minute local (Asia/Jerusalem, naive) timestamps marking interval start."""
    return pd.date_range(f"{start} 00:00", f"{end} 23:45", freq="15min")


def clear_sky_ghi(ts: pd.DatetimeIndex) -> np.ndarray:
    """Clear-sky global horizontal irradiance (W/m²) at mid-interval."""
    mid = ts + pd.Timedelta(minutes=7.5)
    n = mid.day_of_year.to_numpy()
    lat = np.radians(config.SITE_LAT)
    decl = np.radians(23.45 * np.sin(np.radians(360 / 365 * (284 + n))))
    b = np.radians(360 * (n - 81) / 365)
    eot_min = 9.87 * np.sin(2 * b) - 7.53 * np.cos(b) - 1.5 * np.sin(b)
    clock_min = mid.hour.to_numpy() * 60 + mid.minute.to_numpy()
    solar_min = clock_min - UTC_OFFSET_H * 60 + 4 * config.SITE_LON + eot_min
    hour_angle = np.radians(15 * (solar_min / 60 - 12))
    cos_z = np.sin(lat) * np.sin(decl) + np.cos(lat) * np.cos(decl) * np.cos(hour_angle)
    cos_z = np.clip(cos_z, 0, None)
    with np.errstate(divide="ignore", over="ignore"):
        ghi = np.where(cos_z > 0.01, 1098 * cos_z * np.exp(-0.057 / np.maximum(cos_z, 0.01)), 0.0)
    return ghi


def typical_max_temp(dates: pd.DatetimeIndex) -> np.ndarray:
    """Typical daily max temperature for the Negev: ~27°C mid-April rising to ~36°C in July."""
    doy = dates.day_of_year.to_numpy()
    frac = np.clip((doy - 102) / (190 - 102), 0, 1)
    return 27 + 9 * (0.5 - 0.5 * np.cos(np.pi * frac))


def ambient_profile(ts: pd.DatetimeIndex, tmax_by_date: pd.Series) -> np.ndarray:
    """Diurnal ambient temperature: min at 05:00, max at 15:00, daily swing 14°C."""
    tmax = tmax_by_date.reindex(ts.normalize()).to_numpy()
    tmin = tmax - 14
    h = ts.hour.to_numpy() + ts.minute.to_numpy() / 60 + 0.125
    rising = (h >= 5) & (h < 15)
    shape = np.where(
        rising,
        0.5 - 0.5 * np.cos(np.pi * (h - 5) / 10),
        0.5 + 0.5 * np.cos(np.pi * (((h - 15) % 24) / 14)),
    )
    return tmin + (tmax - tmin) * shape


@dataclass
class Weather:
    ts: pd.DatetimeIndex
    irradiance: np.ndarray       # W/m², measured at site sensor
    ambient: np.ndarray          # °C
    module: np.ndarray           # °C
    daily: pd.DataFrame          # per-date: max_temp_c, cloud_cover_pct, dust_event, clearness


def make_weather(rng: np.random.Generator, ts: pd.DatetimeIndex | None = None) -> Weather:
    ts = timestamps() if ts is None else ts
    dates = pd.DatetimeIndex(sorted(set(ts.normalize())))
    keys = dates.strftime("%Y-%m-%d")

    tmax = typical_max_temp(dates) + rng.normal(0, 1.0, len(dates))
    clearness = np.ones(len(dates))
    cloud_pct = np.zeros(len(dates))
    dust = np.zeros(len(dates), dtype=int)
    for i, (d, k) in enumerate(zip(dates, keys)):
        if d.month in (4, 5) and rng.random() < (0.22 if d.month == 4 else 0.10):
            clearness[i] = rng.uniform(0.55, 0.9)  # partly cloudy spring day
            cloud_pct[i] = round((1 - clearness[i]) * 150)
        if "2026-07-01" <= k <= "2026-07-11":
            tmax[i] += EARLY_JULY_EXTRA_HEAT_C
            clearness[i] = rng.uniform(*EARLY_JULY_HAZE)
            cloud_pct[i] = 3
        if k == DUST_STORM_DATE:
            clearness[i] = 0.78
            dust[i] = 1
        if k in HEAT_WAVE:
            tmax[i] = HEAT_WAVE[k]
    daily = pd.DataFrame(
        {"max_temp_c": tmax.round(1), "cloud_cover_pct": cloud_pct, "dust_event": dust, "clearness": clearness},
        index=keys,
    )

    ghi = clear_sky_ghi(ts)
    day_clear = daily["clearness"].reindex(ts.strftime("%Y-%m-%d")).to_numpy()
    cloudy = day_clear < 0.92
    jitter = np.where(cloudy, rng.normal(0, 0.12, len(ts)), rng.normal(0, 0.005, len(ts)))
    irr = np.clip(ghi * np.clip(day_clear + jitter, 0.2, 1.02), 0, None)

    tmax_series = pd.Series(tmax, index=dates)
    ambient = ambient_profile(ts, tmax_series)
    module = ambient + 25 * irr / 1000
    return Weather(ts, irr.round(1), ambient.round(1), module.round(1), daily)


def typical_weather(ts: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """Irradiance and module temperature of a 'typical year' — what the production plan assumes."""
    dates = pd.DatetimeIndex(sorted(set(ts.normalize())))
    tmax = pd.Series(typical_max_temp(dates), index=dates)
    clear = np.array([TYPICAL_CLEARNESS.get(m, 1.0) for m in ts.month])
    irr = clear_sky_ghi(ts) * clear
    module = ambient_profile(ts, tmax) + 25 * irr / 1000
    return irr, module


def soiling_factor(ts: pd.DatetimeIndex) -> np.ndarray:
    """Site-wide soiling factor per timestamp (1.0 = clean). Resets on cleaning; no rain after 9.4."""
    days = pd.DatetimeIndex(sorted(set(ts.normalize())))
    resets = [pd.Timestamp(LAST_RAIN_DATE)] + [pd.Timestamp(d) for d in CLEANING_DATES]
    storm = pd.Timestamp(DUST_STORM_DATE)
    values = {}
    for d in days:
        last_reset = max(r for r in resets if r <= d)
        f = 1 - SOILING_RATE_PER_DAY * (d - last_reset).days
        if last_reset < storm <= d:
            f -= DUST_STORM_DROP
        values[d] = f
    return pd.Series(values).reindex(ts.normalize()).to_numpy()


def degradation_factor(model: str, ts: pd.DatetimeIndex, actual: bool = True) -> np.ndarray:
    rate = (DEGRADATION_ACTUAL if actual else DEGRADATION_SPEC)[model]
    years = (ts - pd.Timestamp(INSTALL_DATES[model])).days.to_numpy() / 365.25
    return 1 - rate * years


def ac_power(irr: np.ndarray, module: np.ndarray, factor: np.ndarray | float = 1.0) -> np.ndarray:
    """AC output (kW) of one central inverter: DC from irradiance & temperature, clipped at AC rating."""
    dc = irr / 1000 * config.INVERTER_DC_KWP * (1 - TEMP_COEFF * (module - 25)) * factor
    return np.clip(dc * INVERTER_EFF, 0, config.INVERTER_AC_KW)
