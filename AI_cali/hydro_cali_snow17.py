#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
hydro_cali_snow17.py - CREST + Snow17 calibration variant

Extends hydro_cali_main.py with Snow17 snow modeling support.
Includes temperature forcing and 8 calibratable Snow17 parameters:
  uadj, mbase, mfmax, mfmin, tipm, nmf, plwhc, scf
"""

import argparse
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Any, Union, Iterable

import requests
import rasterio
import numpy as np
from osgeo import gdal
from rasterio.coords import BoundingBox
from rasterio.windows import from_bounds
from tqdm import tqdm

# ----------------------------- constants ---------------------------------
MI2_TO_KM2 = 2.58999


# ------------------------ USGS helpers (robust) --------------------------
@dataclass
class UsgsSiteInfo:
    site_no: str
    latitude: float
    longitude: float
    drainage_area_km2: Optional[float]  # may be None


def _parse_rdb_site(text: str, site_no: str):
    """Parse NWIS RDB (siteOutput=expanded) and return (lat, lon, area_km2 or None)."""
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    if len(lines) < 3:
        raise ValueError("RDB response is incomplete.")
    header = lines[0].strip().split("\t")
    rows = [ln.strip().split("\t") for ln in lines[2:] if ln.strip()]
    records = [dict(zip(header, row)) for row in rows]
    rec = next((r for r in records if r.get("site_no") == site_no),
               (records[0] if records else None))
    if not rec:
        raise ValueError(f"Site {site_no} not found in RDB.")

    lat = float(rec["dec_lat_va"])
    lon = float(rec["dec_long_va"])
    da_km2 = None
    mi2 = (rec.get("drain_area_va") or "").strip()
    if mi2 and mi2.upper() != "NA":
        try:
            da_km2 = float(mi2) * MI2_TO_KM2
        except ValueError:
            da_km2 = None
    return lat, lon, da_km2


def _extract_drnarea_from_streamstats(obj: Union[dict, list]) -> Optional[float]:
    """Search any nested 'parameters' for DRNAREA and return km^2."""
    if isinstance(obj, dict):
        params = obj.get("parameters")
        if isinstance(params, list):
            for p in params:
                code = str(p.get("code", "")).upper()
                if code == "DRNAREA":
                    val = p.get("value")
                    units = (p.get("unit") or p.get("units") or "").lower()
                    if val is None:
                        continue
                    try:
                        val = float(val)
                    except (TypeError, ValueError):
                        continue
                    if "square kilometer" in units or "sq km" in units or "km" in units:
                        return val
                    return val * MI2_TO_KM2
        for v in obj.values():
            got = _extract_drnarea_from_streamstats(v)
            if got is not None:
                return got
    elif isinstance(obj, list):
        for item in obj:
            got = _extract_drnarea_from_streamstats(item)
            if got is not None:
                return got
    return None


def _streamstats_drainage_area_km2(lat: float, lon: float, timeout: int = 30) -> Optional[float]:
    """Call StreamStats watershed service (no explicit rcode) and read DRNAREA."""
    url = "https://streamstats.usgs.gov/streamstatsservices/watershed.geojson"
    params = {
        "x": lon, "y": lat, "crs": 4326,
        "includeparameters": "true",
        "includefeatures": "false",
        "simplify": "true",
    }
    r = requests.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return _extract_drnarea_from_streamstats(data)


def get_usgs_site_info(site_no: str, timeout: int = 20) -> UsgsSiteInfo:
    """Fetch site lon/lat and drainage area (km^2)."""
    base = "https://waterservices.usgs.gov/nwis/site/"
    headers = {"User-Agent": "python-requests/usgs-helper"}
    params_rdb = {"sites": site_no, "format": "rdb", "siteOutput": "expanded", "siteStatus": "all"}
    resp = requests.get(base, params=params_rdb, headers=headers, timeout=timeout)
    resp.raise_for_status()
    lat, lon, da_km2 = _parse_rdb_site(resp.text, site_no)
    if da_km2 is None:
        try:
            da_km2 = _streamstats_drainage_area_km2(lat, lon, timeout=max(30, timeout))
        except Exception:
            pass
    return UsgsSiteInfo(site_no=site_no, latitude=lat, longitude=lon, drainage_area_km2=da_km2)


# --------------------- control.txt templating utilities -------------------
SNOW17_TEMPLATE = """[Basic]
DEM={DEM_PATH}
DDM={DDM_PATH}
FAM={FAM_PATH}
PROJ=geographic
ESRIDDM=true
SelfFAM=false

[PrecipForcing MRMS]
TYPE=TIF
UNIT=mm/h
FREQ=1h
LOC={PRECIP_PATH}
NAME={PRECIP_NAME}

[PETForcing PET]
TYPE=TIF
UNIT=mm/100d
FREQ=d
LOC={PET_PATH}
NAME={PET_NAME}

[TEMPForcing TEMP]
TYPE=TIF
UNIT={TEMP_UNIT}
FREQ={TEMP_FREQ}
LOC={TEMP_PATH}
NAME={TEMP_NAME}

[Gauge {SITE_NO}]
LON={LON}
LAT={LAT}
OBS={OBS_PATH}
OUTPUTTS=TRUE
WANTCO=TRUE
BASINAREA={BASINAREA}

[Basin 0]
GAUGE={SITE_NO}

[CrestParamSet CrestParam]
gauge={SITE_NO}
WM_GRID={WM_GRID}
IM_GRID={IM_GRID}
FC_GRID={FC_GRID}
B_GRID={B_GRID}
wm={WM}
b={B}
im={IM}
ke={KE}
fc={FC}
iwu={IWU}

[kwparamset KWParam]
gauge={SITE_NO}
leaki_grid={LEAKI_GRID}
alpha_grid={ALPHA_GRID}
beta_grid={BETA_GRID}
alpha0_grid={ALPHA0_GRID}
under={UNDER}
leaki={LEAKI}
th={TH}
isu={ISU}
alpha={ALPHA}
beta={BETA}
alpha0={ALPHA0}

[snow17paramset SnowParam]
gauge={SITE_NO}
uadj={UADJ}
mbase={MBASE}
mfmax={MFMAX}
mfmin={MFMIN}
tipm={TIPM}
nmf={NMF}
plwhc={PLWHC}
scf={SCF}

[Task warmup]
STYLE=SIMU
MODEL={MODEL}
SNOW=SNOW17
ROUTING={ROUTING}
BASIN=0
PRECIP=MRMS
PET=PET
TEMP=TEMP
SNOW_PARAM_SET=SnowParam
OUTPUT={RESULTS_OUTDIR}
PARAM_SET=CrestParam
ROUTING_PARAM_Set=KWParam
TIMESTEP={TIME_STEP}
STATES={RESULTS_OUTDIR}
TIME_STATE={WARMUP_TIME_STATE}
TIME_BEGIN={WARMUP_TIME_BEGIN}
TIME_END={WARMUP_TIME_END}

[Task Simu]
STYLE=SIMU
MODEL={MODEL}
SNOW=SNOW17
ROUTING={ROUTING}
BASIN=0
PRECIP=MRMS
PET=PET
TEMP=TEMP
SNOW_PARAM_SET=SnowParam
STATES={RESULTS_OUTDIR}
OUTPUT={RESULTS_OUTDIR}
PARAM_SET=CrestParam
ROUTING_PARAM_Set=KWParam
TIMESTEP={TIME_STEP}
TIME_BEGIN={TIME_BEGIN}
TIME_END={TIME_END}

[Execute]
TASK=warmup
TASK=Simu
""".rstrip() + "\n"


def _format_lat(lat: float) -> str:
    return f"{lat:.4f}"


def _format_lon(lon: float) -> str:
    return f"{lon:.4f}"


def _format_area_km2(area: float) -> str:
    return f"{area:.2f}"


def build_control_text(template: str,
                       site_no: str,
                       lon: float,
                       lat: float,
                       basin_km2: Optional[float],
                       **kwargs) -> str:
    """Fill the control template with all values."""
    return template.format(
        SITE_NO=site_no,
        LON=_format_lon(lon),
        LAT=_format_lat(lat),
        BASINAREA=_format_area_km2(basin_km2) if basin_km2 is not None else "NA",
        **kwargs
    )


# --------------------------- calibration runner --------------------------
def try_import_manager():
    """Import TwoStageCalibrationManager from common locations."""
    try:
        from hydrocalib.agents.manager import TwoStageCalibrationManager
        return TwoStageCalibrationManager
    except Exception:
        try:
            from aquah_cali.hydrocalib.agents.manager import TwoStageCalibrationManager
            return TwoStageCalibrationManager
        except Exception as e:
            raise ImportError(
                "Cannot import TwoStageCalibrationManager. "
                "Ensure 'hydrocalib' (or 'aquah_cali.hydrocalib') is importable."
            ) from e


# ------------------------------ CLI main ---------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="CREST + Snow17 calibration driver",
        fromfile_prefix_chars='@'
    )

    # Required core
    p.add_argument("--site_num", required=True, help="USGS gauge id, e.g., 08069000")

    # Root folders
    p.add_argument("--basic_data_path", required=True,
                   help="Folder containing basic terrain data files")
    p.add_argument("--basic_data_name", default="usa",
                   help="Base name for terrain files (e.g., 'usa' for usa_dem.tif, usa_dir.tif, usa_acc.tif)")
    p.add_argument("--default_param_dir", required=True,
                   help="Folder containing crest_params/ and kw_params/ subfolders")

    # Folder layout
    p.add_argument("--cali_set_dir", default="./cali_set",
                   help="Base folder to hold <site>_<tag>/control.txt")
    p.add_argument("--cali_tag", default="2018", help="Suffix tag for the calibration folder name")
    p.add_argument("--folder_label", default=None,
                   help="Extra label appended to the calibration folder; defaults to creation timestamp (YYYYMMDDHHmm)")
    p.add_argument("--temp_results_dir", default=None,
                   help="Optional scratch/temp directory for intermediate simulation results")

    # Forcings (use local directories when providing your own data)
    p.add_argument("--precip_path", required=True,
                   help="Directory of precipitation rasters")
    p.add_argument("--precip_name", required=True,
                   help="File name pattern for precip rasters")
    p.add_argument("--skip_precip_clip", action="store_true",
                   help="Use precip_path as-is without clipping to basin")
    p.add_argument("--pet_path", required=True,
                   help="Directory of PET rasters")
    p.add_argument("--pet_name", required=True,
                   help="File name pattern for PET rasters")
    
    # Temperature forcing for Snow17
    p.add_argument("--temp_path", required=True,
                   help="Directory of temperature rasters for Snow17")
    p.add_argument("--temp_name", required=True,
                   help="File name pattern for temperature rasters")
    p.add_argument("--temp_unit", default="C",
                   help="Temperature unit (C or F); default=C")
    p.add_argument("--temp_freq", default="1h",
                   help="Temperature data frequency; default=1h")

    # Gauge CSV: either download to gauge_outdir or provide existing file
    p.add_argument("--gauge_outdir", default=None,
                   help="Folder to save USGS hourly CSV when downloading")
    p.add_argument("--gauge_csv_path", default=None,
                   help="Path to existing gauge observation CSV")
    p.add_argument("--gauge_lat", type=float, default=None,
                   help="Gauge latitude (required when --gauge_csv_path is set)")
    p.add_argument("--gauge_lon", type=float, default=None,
                   help="Gauge longitude (required when --gauge_csv_path is set)")
    p.add_argument("--gauge_drainage_area_km2", type=float, default=None,
                   help="Drainage area in km²")
    p.add_argument("--results_outdir", required=True, help="CREST outputs folder")

    # Time config
    p.add_argument("--time_begin", required=True, help="YYYYMMDDhhmm")
    p.add_argument("--time_end", required=True, help="YYYYMMDDhhmm")
    p.add_argument("--time_step", default="1h", help="CREST time step")
    p.add_argument("--warmup_months", type=int, default=6,
                   help="Number of months before time_begin for warmup (default: 6)")
    p.add_argument("--state_file_dir", default=None,
                   help="Path to existing state file directory; if provided, warmup run is skipped")
    # Test/validation run configuration
    p.add_argument("--test_time_begin", default=None,
                   help="Validation period start (YYYYMMDDhhmm). If not specified, auto-calculated as 6 months after calibration end (or 6 months before calibration start if that's in the future)")
    p.add_argument("--test_time_end", default=None,
                   help="Validation period end (YYYYMMDDhhmm). If not specified, auto-calculated as test_time_begin + calibration duration")
    p.add_argument("--test_warmup_begin", default=None,
                   help="Validation warmup start (YYYYMMDDhhmm). If not specified, auto-calculated as 6 months before test_time_begin")
    p.add_argument("--test_warmup_end", default=None,
                   help="Validation warmup end (YYYYMMDDhhmm). If not specified, same as test_time_begin")
    p.add_argument("--test_state_file_dir", default=None,
                   help="Path to existing state file directory for test/validation runs; if provided, test warmup run is skipped")
    p.add_argument("--test_time_step", default="1h")
    p.add_argument("--test_eval_start", default=None,
                   help="Validation evaluation start (YYYY-MM-DD HH:MM). If not specified, uses test_time_begin")
    p.add_argument("--test_eval_end", default=None,
                   help="Validation evaluation end (YYYY-MM-DD HH:MM). If not specified, uses test_time_end")
    p.add_argument("--disable_test_run", action="store_true")

    # Model/routing
    p.add_argument("--model", default="CREST")
    p.add_argument("--routing", default="KW")

    # Model executable
    p.add_argument("--ef5_model_dir", default=None)
    p.add_argument("--ef5_executable", default=None)

    # CREST parameter defaults
    p.add_argument("--wm", type=float, default=3.0)
    p.add_argument("--b", type=float, default=1.2)
    p.add_argument("--im", type=float, default=0.01)
    p.add_argument("--ke", type=float, default=0.5)
    p.add_argument("--fc", type=float, default=0.4)
    p.add_argument("--iwu", type=float, default=25.0)
    
    # KW routing parameter defaults
    p.add_argument("--under", type=float, default=7.0)
    p.add_argument("--leaki", type=float, default=3.0)
    p.add_argument("--th", type=float, default=10.0)
    p.add_argument("--isu", type=float, default=0.0)
    p.add_argument("--alpha", type=float, default=1.2)
    p.add_argument("--beta", type=float, default=1.0)
    p.add_argument("--alpha0", type=float, default=1.0)
    
    # Snow17 parameter defaults (will be calibrated)
    p.add_argument("--uadj", type=float, default=10.0,
                   help="Wind adjustment factor")
    p.add_argument("--mbase", type=float, default=-0.80,
                   help="Base temperature for snowmelt (°C)")
    p.add_argument("--mfmax", type=float, default=0.85,
                   help="Maximum melt factor")
    p.add_argument("--mfmin", type=float, default=0.26,
                   help="Minimum melt factor")
    p.add_argument("--tipm", type=float, default=0.10,
                   help="Antecedent temperature index parameter")
    p.add_argument("--nmf", type=float, default=0.28,
                   help="Negative melt factor")
    p.add_argument("--plwhc", type=float, default=0.10,
                   help="Percent liquid water holding capacity")
    p.add_argument("--scf", type=float, default=1.55,
                   help="Snow correction factor")

    # Downloader invocation
    p.add_argument("--python_exec", default=sys.executable)
    p.add_argument("--usgs_script_path", default="./usgs_gauge_download.py")
    p.add_argument("--skip_gauge_download", action="store_true")
    p.add_argument("--skip_download", action="store_true", dest="skip_gauge_download")

    # Calibration manager knobs
    p.add_argument("--n_candidates", type=int, default=8)
    p.add_argument("--n_peaks", type=int, default=3)
    p.add_argument("--max_rounds", type=int, default=10)
    p.add_argument("--objective", choices=["nse", "kge", "cc"], default="nse")
    p.add_argument("--failure_patient", type=int, default=5)
    p.add_argument("--exp_prefix", default="")
    p.add_argument("--model_type", default="")
    p.add_argument("--memory-cutoff", dest="memory_cutoff", type=int, default=None)
    p.add_argument("--physics_information_off", action="store_true", default=False)
    p.add_argument("--image_input_off", action="store_true", default=False)
    p.add_argument("--image_type", choices=["fdc", "hydrograph", "noimage", "noboth"], default="fdc")
    p.add_argument("--detail_output", action="store_true", default=False)
    
    # Snowmelt-season plotting (Northern Hemisphere)
    p.add_argument("--plot_all_events", action="store_true", default=False,
                   help="Disable melt-season filtering and plot all detected peak events")
    p.add_argument("--melt_season_months", default="3,4,5,6,7",
                   help="Comma-separated months treated as NH snowmelt season for event plots (default: 3,4,5,6,7)")

    return p.parse_args()


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _current_timestamp_label() -> str:
    return datetime.now().strftime("%Y%m%d%H%M")


def _compute_precip_bounds(lat: float, lon: float, drainage_area_km2: Optional[float]) -> Optional[BoundingBox]:
    if drainage_area_km2 is None or drainage_area_km2 <= 0:
        return None
    x_deg = math.sqrt(drainage_area_km2) / 100.0
    half_span = 2 * x_deg
    return BoundingBox(
        left=lon - half_span,
        bottom=lat - half_span,
        right=lon + half_span,
        top=lat + half_span,
    )


def _iter_precip_files(src_dir: Path) -> Iterable[Path]:
    for path in sorted(src_dir.iterdir()):
        if path.is_file() and path.suffix.lower() in {".tif", ".tiff"}:
            yield path


def _extract_datetime_from_precip_filename(filename: str, pattern: str) -> Optional[datetime]:
    """Extract datetime from precipitation filename using the pattern.
    
    Pattern example: GaugeCorr_QPE_01H_00.00_YYYYMMDD-HH0000.grib2.tif
    Filename example: GaugeCorr_QPE_01H_00.00_20180101-000000.grib2.tif
    """
    import re
    
    # Escape special regex characters FIRST, before adding capture groups
    pattern_regex = re.escape(pattern)
    # Now replace the escaped date placeholders with capture groups
    pattern_regex = pattern_regex.replace("YYYY", r"(\d{4})").replace("MM", r"(\d{2})").replace("DD", r"(\d{2})").replace("HH", r"(\d{2})")
    
    match = re.match(pattern_regex, filename)
    if not match:
        return None
    
    try:
        year, month, day, hour = match.groups()[:4]
        return datetime(int(year), int(month), int(day), int(hour))
    except (ValueError, IndexError):
        return None


def _clip_raster(src_path: Path, dst_path: Path, bounds: BoundingBox) -> None:
    output_path = dst_path
    nodata_val = -9999

    src_ds = gdal.Open(str(src_path))
    if src_ds is None:
        raise ValueError(f"Could not open file {src_path}")

    try:
        with rasterio.open(src_path) as src:
            window = from_bounds(bounds.left, bounds.bottom, bounds.right, bounds.top, src.transform)
            clipped_data = src.read(1, window=window)
            clipped_data = np.where((clipped_data > 1000) | (clipped_data < 0), nodata_val, clipped_data)
            clipped_data = clipped_data.astype(np.float32)

            clipped_transform = rasterio.windows.transform(window, src.transform)

            new_meta = {
                "driver": "GTiff",
                "height": clipped_data.shape[0],
                "width": clipped_data.shape[1],
                "count": 1,
                "dtype": "float32",
                "crs": src.crs,
                "transform": clipped_transform,
                "nodata": nodata_val,
                "compress": "none",
            }

            output_path.parent.mkdir(parents=True, exist_ok=True)
            with rasterio.open(output_path, "w", **new_meta) as dst:
                dst.write(clipped_data, 1)
    finally:
        src_ds = None


def clip_mrms_dataset(src_dir: str, dst_dir: str, bounds: BoundingBox, 
                      time_begin: Optional[str] = None, time_end: Optional[str] = None,
                      precip_pattern: Optional[str] = None) -> str:
    """Clip MRMS GeoTIFF files in ``src_dir`` into ``dst_dir``, optionally filtering by time range.

    Keeps filenames intact so downstream CREST ingestion remains unchanged.
    Displays a progress bar while clipping.
    
    Args:
        src_dir: Source directory containing precipitation rasters
        dst_dir: Destination directory for clipped rasters
        bounds: Bounding box for spatial clipping
        time_begin: Start time in YYYYMMDDhhmm format (optional, filters files by time if provided)
        time_end: End time in YYYYMMDDhhmm format (optional)
        precip_pattern: Filename pattern for parsing dates, e.g. 'GaugeCorr_QPE_YYYYMMDD-HH0000.grib2.tif'
    """
    
    src_path = Path(src_dir)
    dst_path = Path(dst_dir)
    ensure_dir(str(dst_path))

    if not src_path.exists():
        raise FileNotFoundError(f"MRMS source directory not found: {src_path}")

    all_tif_files = list(_iter_precip_files(src_path))
    if not all_tif_files:
        print(f"[WARN] No MRMS raster files found under {src_path}; skipping clipping.")
        return str(dst_path)

    # Filter files by time range if time parameters are provided
    tif_files = all_tif_files
    if time_begin and time_end and precip_pattern:
        start_dt = datetime.strptime(time_begin, "%Y%m%d%H%M")
        end_dt = datetime.strptime(time_end, "%Y%m%d%H%M")
        
        print(f"[DEBUG] Time range filter: {time_begin} to {time_end}")
        print(f"[DEBUG] Precip pattern: {precip_pattern}")
        print(f"[DEBUG] Example filename: {all_tif_files[0].name if all_tif_files else 'N/A'}")
        
        filtered_files = []
        parsed_count = 0
        for tif_file in all_tif_files:
            file_dt = _extract_datetime_from_precip_filename(tif_file.name, precip_pattern)
            if file_dt:
                parsed_count += 1
                if start_dt <= file_dt <= end_dt:
                    filtered_files.append(tif_file)
        
        print(f"[DEBUG] Successfully parsed {parsed_count} out of {len(all_tif_files)} filenames")
        tif_files = filtered_files
        print(f"[INFO] Filtered {len(all_tif_files)} files to {len(tif_files)} files within time range {time_begin} to {time_end}")
    
    if not tif_files:
        print(f"[WARN] No MRMS files found within the specified time range; skipping clipping.")
        return str(dst_path)

    existing = list(_iter_precip_files(dst_path))
    if existing:
        src_names = {p.name for p in tif_files}
        dst_names = {p.name for p in existing}
        if src_names == dst_names:
            print(f"[INFO] Using existing clipped MRMS data at {dst_path}")
            return str(dst_path)

        print(f"[INFO] Refreshing clipped MRMS data in {dst_path} to match source files")
        for path in existing:
            path.unlink()

    print(f"[INFO] Clipping {len(tif_files)} MRMS files to {dst_path} ...")
    for tif in tqdm(tif_files, desc="Clipping MRMS", unit="file"):
        dst_file = dst_path / tif.name
        _clip_raster(tif, dst_file, bounds)

    return str(dst_path)


def build_obs_csv_path(gauge_outdir: str, site_no: str) -> str:
    ensure_dir(gauge_outdir)
    return os.path.join(gauge_outdir, f"USGS_{site_no}_1h_UTC.csv")


def run_usgs_downloader(python_exec: str,
                        script_path: str,
                        site_no: str,
                        time_begin: str,
                        time_end: str,
                        test_time_end: Optional[str],
                        time_step: str,
                        outdir: str) -> None:
    def _max_time_str(*times: str) -> str:
        parsed = [datetime.strptime(t[:10], "%Y%m%d%H") for t in times if t]
        return max(parsed).strftime("%Y%m%d%H")

    download_end = _max_time_str(time_end, test_time_end)
    cmd = [
        python_exec, script_path,
        "--site_num", site_no,
        "--time_start", time_begin[:10],
        "--time_end", download_end,
        "--time_step", time_step,
        "--output", outdir
    ]
    print("[INFO] Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)


def write_control_file(control_folder: str, control_text: str) -> str:
    ensure_dir(control_folder)
    out_path = os.path.join(control_folder, "control.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(control_text)
    return out_path


def ensure_abs_path(path: str) -> str:
    if path is None:
        return path
    path = os.path.expanduser(path)
    if os.path.isabs(path):
        return path
    return os.path.abspath(os.path.join(os.getcwd(), path))


def main():
    args = parse_args()
    site = args.site_num
    
    # By default (Snow17), only plot peak events that fall in NH melt season.
    args.plot_melt_season_only = not bool(getattr(args, "plot_all_events", False))

    if not args.folder_label:
        args.folder_label = _current_timestamp_label()
    if args.model_type:
        args.folder_label = f"{args.folder_label}_{args.model_type}"

    # Resolve paths
    args.basic_data_path = ensure_abs_path(args.basic_data_path)
    args.default_param_dir = ensure_abs_path(args.default_param_dir)
    args.cali_set_dir = ensure_abs_path(args.cali_set_dir)
    args.precip_path = ensure_abs_path(args.precip_path)
    args.pet_path = ensure_abs_path(args.pet_path)
    args.temp_path = ensure_abs_path(args.temp_path)
    if args.gauge_csv_path:
        args.gauge_csv_path = ensure_abs_path(args.gauge_csv_path)
    if args.gauge_outdir:
        args.gauge_outdir = ensure_abs_path(args.gauge_outdir)
    args.results_outdir = ensure_abs_path(args.results_outdir)
    args.usgs_script_path = ensure_abs_path(args.usgs_script_path)
    if args.temp_results_dir:
        args.temp_results_dir = ensure_abs_path(args.temp_results_dir)
    args.exp_prefix = (args.exp_prefix or "").strip()

    # Resolve EF5 executable
    if args.ef5_executable:
        ef5_executable = ensure_abs_path(args.ef5_executable)
    elif args.ef5_model_dir:
        ef5_executable = os.path.join(ensure_abs_path(args.ef5_model_dir), "bin", "ef5")
    else:
        ef5_executable = None

    # Calculate warmup times (6 months before time_begin by default)
    from dateutil.relativedelta import relativedelta
    time_begin_dt = datetime.strptime(args.time_begin, "%Y%m%d%H%M")
    time_end_dt = datetime.strptime(args.time_end, "%Y%m%d%H%M")
    warmup_time_begin_dt = time_begin_dt - relativedelta(months=args.warmup_months)
    warmup_time_begin = warmup_time_begin_dt.strftime("%Y%m%d%H%M")
    warmup_time_end = args.time_begin  # Warmup ends when simulation begins
    warmup_time_state = warmup_time_end
    
    # Check if user provided state file directory
    skip_warmup = args.state_file_dir is not None
    if skip_warmup:
        print(f"[INFO] Using provided state file directory: {args.state_file_dir}")
        print(f"[INFO] Skipping warmup run")
    else:
        print(f"[INFO] Warmup period: {warmup_time_begin} to {warmup_time_end} ({args.warmup_months} months)")
    
    # Auto-calculate test/validation times if not provided
    if not args.disable_test_run:
        today = datetime.now()
        calibration_duration = time_end_dt - time_begin_dt
        
        if args.test_time_begin is None or args.test_time_end is None:
            print("[INFO] Auto-calculating test/validation period...")
            
            # Try 6 months after calibration end
            test_begin_candidate = time_end_dt + relativedelta(months=6)
            test_end_candidate = test_begin_candidate + calibration_duration
            
            # Check if this would be in the future
            if test_end_candidate > today:
                print(f"[INFO]   6 months after calibration end ({test_end_candidate.strftime('%Y%m%d%H%M')}) is beyond present day")
                print(f"[INFO]   Using 6 months before calibration start instead")
                test_end_candidate = time_begin_dt - relativedelta(months=6)
                test_begin_candidate = test_end_candidate - calibration_duration
            else:
                print(f"[INFO]   Using 6 months after calibration end")
            
            if args.test_time_begin is None:
                args.test_time_begin = test_begin_candidate.strftime("%Y%m%d%H%M")
            if args.test_time_end is None:
                args.test_time_end = test_end_candidate.strftime("%Y%m%d%H%M")
        
        # Calculate test warmup times
        test_time_begin_dt = datetime.strptime(args.test_time_begin, "%Y%m%d%H%M")
        test_time_end_dt = datetime.strptime(args.test_time_end, "%Y%m%d%H%M")
        
        if args.test_warmup_begin is None:
            test_warmup_begin_dt = test_time_begin_dt - relativedelta(months=6)
            args.test_warmup_begin = test_warmup_begin_dt.strftime("%Y%m%d%H%M")
        
        if args.test_warmup_end is None:
            args.test_warmup_end = args.test_time_begin
        
        # Auto-calculate test eval times
        if args.test_eval_start is None:
            args.test_eval_start = test_time_begin_dt.strftime("%Y-%m-%d %H:%M")
        
        if args.test_eval_end is None:
            args.test_eval_end = test_time_end_dt.strftime("%Y-%m-%d %H:%M")
        
        print(f"[INFO] Test/validation configuration:")
        print(f"[INFO]   Warmup: {args.test_warmup_begin} to {args.test_warmup_end}")
        print(f"[INFO]   Simulation: {args.test_time_begin} to {args.test_time_end}")
        print(f"[INFO]   Evaluation: {args.test_eval_start} to {args.test_eval_end}")
    
    # Build terrain data paths with user-provided base name
    dem_path = os.path.join(args.basic_data_path, f"{args.basic_data_name}_dem.tif")
    ddm_path = os.path.join(args.basic_data_path, f"{args.basic_data_name}_dir.tif")
    fam_path = os.path.join(args.basic_data_path, f"{args.basic_data_name}_acc.tif")

    crest_dir = os.path.join(args.default_param_dir, "crest_params")
    kw_dir = os.path.join(args.default_param_dir, "kw_params")

    wm_grid = os.path.join(crest_dir, "wm_usa.tif")
    im_grid = os.path.join(crest_dir, "im_usa.tif")
    fc_grid = os.path.join(crest_dir, "ksat_usa.tif")
    b_grid = os.path.join(crest_dir, "b_usa.tif")

    leaki_grid = os.path.join(kw_dir, "leaki_usa.tif")
    alpha_grid = os.path.join(kw_dir, "alpha_usa.tif")
    beta_grid = os.path.join(kw_dir, "beta_usa.tif")
    alpha0_grid = os.path.join(kw_dir, "alpha0_usa.tif")

    # Resolve gauge location
    if args.gauge_csv_path:
        if args.gauge_lat is None or args.gauge_lon is None:
            raise ValueError(
                "When using --gauge_csv_path, --gauge_lat and --gauge_lon are required."
            )
        info = UsgsSiteInfo(
            site_no=site,
            latitude=args.gauge_lat,
            longitude=args.gauge_lon,
            drainage_area_km2=args.gauge_drainage_area_km2,
        )
        print(f"[INFO] Using user-provided gauge location: lat={info.latitude:.6f}, lon={info.longitude:.6f}, "
              f"area_km2={'NA' if info.drainage_area_km2 is None else f'{info.drainage_area_km2:.2f}'}")
    else:
        print(f"[INFO] Fetching site info for {site} ...")
        info = get_usgs_site_info(site)
        print(f"[INFO]  lat={info.latitude:.6f}, lon={info.longitude:.6f}, "
              f"area_km2={'NA' if info.drainage_area_km2 is None else f'{info.drainage_area_km2:.2f}'}")

    # Resolve folders and OBS CSV path
    folder_name = f"{site}_{args.cali_tag}_{args.folder_label}"
    if args.exp_prefix:
        folder_name = f"{args.exp_prefix}_{folder_name}"
    control_folder = os.path.join(args.cali_set_dir, folder_name)
    if args.exp_prefix:
        print(f"[INFO] Using exp_prefix={args.exp_prefix}")

    if args.gauge_csv_path:
        obs_csv_path = args.gauge_csv_path
        if not os.path.isfile(obs_csv_path):
            raise FileNotFoundError(f"Gauge CSV not found: {obs_csv_path}")
        print(f"[INFO] Using user-provided gauge data: {obs_csv_path}")
    else:
        if not args.gauge_outdir:
            raise ValueError("Either --gauge_csv_path or --gauge_outdir must be provided.")
        obs_csv_path = build_obs_csv_path(args.gauge_outdir, site)

    # Precip clipping
    if args.skip_precip_clip:
        print("[INFO] Using precip path as-is (--skip_precip_clip); no clipping.")
    else:
        clip_bounds = _compute_precip_bounds(info.latitude, info.longitude, info.drainage_area_km2)
        if clip_bounds is None:
            print("[WARN] Drainage area unknown; skipping MRMS clipping.")
        else:
            # Store clipped MRMS in temp directory if specified (can be large)
            if args.temp_results_dir:
                clip_dir = os.path.join(args.temp_results_dir, folder_name, "data_mrms_clip")
                print(f"[INFO] Clipped MRMS will be stored in temp directory: {clip_dir}")
            else:
                clip_dir = os.path.join(control_folder, "data_mrms_clip")
            # Clip from warmup_time_begin (not time_begin) to include warmup period
            clip_start = warmup_time_begin if not skip_warmup else args.time_begin
            args.precip_path = clip_mrms_dataset(
                args.precip_path, clip_dir, clip_bounds,
                time_begin=clip_start, time_end=args.time_end,
                precip_pattern=args.precip_name
            )

    # Download gauge CSV
    if args.gauge_csv_path:
        print("[INFO] Using user-provided gauge CSV; skipping USGS download.")
    elif not args.skip_gauge_download:
        run_usgs_downloader(
            python_exec=args.python_exec,
            script_path=args.usgs_script_path,
            site_no=site,
            time_begin=args.time_begin,
            time_end=args.time_end,
            test_time_end=args.test_time_end,
            time_step=args.time_step,
            outdir=args.gauge_outdir
        )
    else:
        print("[INFO] Skipping gauge download as requested.")

    # Build control.txt with Snow17 parameters
    control_text = build_control_text(
        template=SNOW17_TEMPLATE,
        site_no=site,
        lon=info.longitude,
        lat=info.latitude,
        basin_km2=info.drainage_area_km2,
        DEM_PATH=dem_path,
        DDM_PATH=ddm_path,
        FAM_PATH=fam_path,
        PRECIP_PATH=args.precip_path,
        PRECIP_NAME=args.precip_name,
        PET_PATH=args.pet_path,
        PET_NAME=args.pet_name,
        TEMP_PATH=args.temp_path,
        TEMP_NAME=args.temp_name,
        TEMP_UNIT=args.temp_unit,
        TEMP_FREQ=args.temp_freq,
        OBS_PATH=obs_csv_path,
        WM_GRID=wm_grid,
        IM_GRID=im_grid,
        FC_GRID=fc_grid,
        B_GRID=b_grid,
        WM=args.wm, B=args.b, IM=args.im, KE=args.ke, FC=args.fc, IWU=args.iwu,
        LEAKI_GRID=leaki_grid, ALPHA_GRID=alpha_grid, BETA_GRID=beta_grid, ALPHA0_GRID=alpha0_grid,
        UNDER=args.under, LEAKI=args.leaki, TH=args.th, ISU=args.isu,
        ALPHA=args.alpha, BETA=args.beta, ALPHA0=args.alpha0,
        UADJ=args.uadj, MBASE=args.mbase, MFMAX=args.mfmax, MFMIN=args.mfmin,
        TIPM=args.tipm, NMF=args.nmf, PLWHC=args.plwhc, SCF=args.scf,
        MODEL=args.model, ROUTING=args.routing,
        RESULTS_OUTDIR=args.results_outdir,
        TIME_STEP=args.time_step,
        WARMUP_TIME_STATE=warmup_time_state,
        WARMUP_TIME_BEGIN=warmup_time_begin,
        WARMUP_TIME_END=warmup_time_end,
        TIME_BEGIN=args.time_begin,
        TIME_END=args.time_end,
    )
    
    # If skip_warmup, comment out the warmup task and use provided state path
    if skip_warmup:
        control_text = control_text.replace("TASK=warmup", "#TASK=warmup")
        # In [Task Simu] section, replace STATES=RESULTS_OUTDIR with STATES=provided_path
        import re
        control_text = re.sub(
            r'(\[Task Simu\].*?STATES=)' + re.escape(args.results_outdir),
            r'\1' + args.state_file_dir,
            control_text,
            flags=re.DOTALL
        )

    # Write control.txt
    control_path = write_control_file(control_folder, control_text)
    print(f"[INFO] control.txt written to: {control_path}")

    # Run calibration
    TwoStageCalibrationManager = try_import_manager()

    test_config = None
    if not args.disable_test_run:
        try:
            from hydrocalib.agents.manager import TestConfig
            test_config = TestConfig(
                enabled=True,
                warmup_begin=args.test_warmup_begin,
                warmup_end=args.test_warmup_end,
                warmup_state=args.test_warmup_end,
                time_begin=args.test_time_begin,
                time_end=args.test_time_end,
                timestep=args.test_time_step,
                eval_start=args.test_eval_start,
                eval_end=args.test_eval_end,
                state_file_dir=ensure_abs_path(args.test_state_file_dir) if args.test_state_file_dir else None,
            )
        except Exception as e:
            print(f"[WARN] Could not configure test simulations: {e}")

    calib = TwoStageCalibrationManager(
        args,
        simu_folder=os.path.relpath(control_folder, start=os.getcwd()),
        gauge_num=site,
        n_candidates=args.n_candidates,
        n_peaks=args.n_peaks,
        memory_cutoff=args.memory_cutoff,
        test_config=test_config,
        objective=args.objective,
        physics_information=not args.physics_information_off,
        image_input=not args.image_input_off,
        image_type=args.image_type,
        failure_patient=args.failure_patient,
        detail_output=args.detail_output,
        ef5_executable=ef5_executable,
        temp_results_dir=args.temp_results_dir,
    )
    print(f"[INFO] Starting calibration (max_rounds={args.max_rounds}) ...")
    print(f"[INFO] Snow17 enabled with 8 calibratable parameters")
    calib.run(max_rounds=args.max_rounds)
    print("[INFO] Calibration finished.")


if __name__ == "__main__":
    main()
