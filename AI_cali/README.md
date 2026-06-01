# hydro_cali_agent

> **AI-powered EF5 calibration companion** – automate data prep, candidate generation, EF5 runs, and diagnostics for rapid watershed experimentation.

## ✨ What you get
- Reproducible scripts to fetch forcing/observation data (`download_data.sh`, `usgs_gauge_download.py`).
- A Python driver (`hydro_cali_main.py`) that assembles EF5 control files, manages results, and coordinates iterative calibration logic.
- Agent utilities (`hydrocalib/agents/*`) that leverage OpenAI models via a `.env` file for proposal generation.

---

## 🚀 Quick start
```bash
# 1) Grab the calibration agent
git clone https://github.com/Skyan1002/hydro_cali_agent.git
cd hydro_cali_agent/

# 2) Download example forcing/obs bundles (2018 to 2019)
chmod +x download_data.sh

./download_data.sh

# OR use docker interactively:
# 1) Build the image
docker build -t hydro-cali .

# 2) Run container
docker run -it --rm -v "$(pwd)/data_cali":/app/data_cali -v "$(pwd)/cali_set":/app/cali_set -v "$(pwd)/.env":/app/.env -v "$(pwd)/cali_args.txt":/app/cali_args.txt hydro-cali /bin/bash

#If you use docker, skip to #5

# 3) Fetch and build EF5 next to this repo
git clone https://github.com/Skyan1002/EF5.git
cd EF5/
autoreconf --force --install
./configure
make
cd ..

# 4) Create your Python environment and install dependencies
python -m venv .venv  # or conda create -n hydro-cali python=3.10
source .venv/bin/activate # or conda activate hydro-cali
pip install -r requirements.txt # or just conda install -c conda-forge pandas numpy matplotlib requests dataretrieval openai python-dotenv

# 5) Provide API keys to the agents
echo "OPENAI_API_KEY=<YOUR_OPENAI_API_KEY>" > .env
```

---

## 🐳 Singularity (HPC)

If you are running on an HPC cluster where Docker is not available, you can use Singularity.

### Option 1: Build Locally & Push to Docker Hub (Recommended)
1. **Local Machine**: Build and push the image to Docker Hub.
   ```bash
   docker login
   # Replace chrimerss with your Docker Hub username
   # Use --platform linux/amd64 to ensure compatibility with most HPC clusters
   docker build --platform linux/amd64 -t chrimerss/hydro-cali:latest .
   docker push chrimerss/hydro-cali:latest
   ```

2. **HPC Cluster**: Pull directly from Docker Hub.
   ```bash
   singularity build hydro-cali.sif docker://chrimerss/hydro-cali:latest
   ```

### Option 2: Build & Convert Locally
If you have Singularity installed on your local machine:
```bash
docker build -t hydro-cali .
singularity build hydro-cali.sif docker-daemon://hydro-cali:latest
# Then transfer hydro-cali.sif to your HPC
```

### Running on HPC
Once you have `hydro-cali.sif` on the cluster:
```bash
singularity run \
  --bind $(pwd)/data_cali:/app/data_cali \
  --bind $(pwd)/.env:/app/.env \
  --bind $(pwd)/cali_args.txt:/app/cali_args.txt \
  hydro-cali.sif python3 hydro_cali_main.py @cali_args.txt --site_num 03284230
```

---

## 🧠 Running the calibration agent
1. Configure `cali_args.txt` with the CLI flags you reuse often (each line contains `--flag value`).
2. Launch the pipeline for a specific gauge:
   ```bash
   python3 hydro_cali_main.py @cali_args.txt --site_num 03284230
   ```
3. Check `cali_set/<site>_<tag>/results/round*/cand_*/` for EF5 outputs and `calibration_history.json` for candidate evolution.

### Using your own data (no online retrieval)
- **Precipitation & PET**: Point `--precip_path` / `--pet_path` to your local directories and set `--precip_name` / `--pet_name` to the file patterns. The program does not download these; it only uses local paths. Use `--skip_precip_clip` to use your precip directory as-is without basin clipping.
- **Gauge observations**: Either (1) put your CSV in `--gauge_outdir` as `USGS_<site_num>_1h_UTC.csv` and use `--skip_gauge_download`, or (2) pass `--gauge_csv_path=/path/to/your/gauge.csv` with `--gauge_lat` and `--gauge_lon` to use that file directly (required for user-defined outlets; optionally add `--gauge_drainage_area_km2` for MRMS clipping).
- **Custom model**: Use `--ef5_model_dir=/path/to/your/EF5` (executable at `<dir>/bin/ef5`) or `--ef5_executable=/path/to/ef5` to run a user-defined hydrological model.
- **Temporary storage**: Use `--temp_results_dir=/scratch/temp` as the main working directory for all temporary files (clipped MRMS, simulation results, logs). Essential for HPC systems with limited home directory quota. Only final calibrated results (`best*/`), calibration history, and control template remain in `--cali_set_dir`.

### CLI reference
| Flag | Purpose |
| --- | --- |
| `--site_num` | USGS gauge identifier that anchors the calibration and data download workflow. |
| `--basic_data_path` | Directory containing basic terrain data files. |
| `--basic_data_name` | Base name for terrain files (default: `usa`). Files must be named `<name>_dem.tif`, `<name>_dir.tif`, `<name>_acc.tif`. |
| `--default_param_dir` | Folder with `crest_params/` & `kw_params/` grids (e.g., `wm_usa.tif`, `alpha_usa.tif`) used as spatial priors. |
| `--cali_set_dir` | Root folder where site-specific subdirectories (control files, histories, plots) are created. Defaults to `./cali_set`. |
| `--cali_tag` | Text appended to the site folder (`<site>_<tag>`) to distinguish multiple experiments (e.g., `2018`, `stormA`). |
| `--folder_label` | Optional extra suffix after `<site>_<tag>` when creating the calibration folder. Defaults to the creation timestamp `YYYYMMDDHHmm`. |
| `--temp_results_dir` | Main working directory for all temporary/intermediate files: clipped MRMS, simulation results (`round*/cand_*/`), logs. Use HPC scratch or fast local storage. Only final best results and history remain in `cali_set_dir`. |
| `--precip_path`, `--precip_name` | Local directory and filename pattern for precipitation rasters. Use your own data here; no auto-download. |
| `--skip_precip_clip` | Use `--precip_path` as-is without clipping to basin (use when providing pre-prepared precip data). |
| `--pet_path`, `--pet_name` | Local directory and filename pattern for PET rasters. Use your own data here; no auto-download. |
| `--gauge_outdir` | Folder where the script saves downloaded USGS CSV files. Required only if not using `--gauge_csv_path`. |
| `--gauge_csv_path` | Path to an existing gauge observation CSV; when set, use this file and skip USGS download. Requires `--gauge_lat` and `--gauge_lon`. |
| `--gauge_lat`, `--gauge_lon` | Gauge latitude and longitude (required when using `--gauge_csv_path` for user-defined outlets). |
| `--gauge_drainage_area_km2` | Drainage area in km² (optional; used for MRMS clipping when using user gauge data). |
| `--results_outdir` | Target directory recorded in the template control file; EF5 run artifacts end up under `<cali_set>/<site>/<results/...` when managed by the runner. |
| `--time_begin`, `--time_end` | Calibration period in `YYYYMMDDhhmm`. Controls data download span and EF5 control file. |
| `--warmup_months` | Number of months before `time_begin` for calibration warmup (default: 6). |
| `--state_file_dir` | Path to existing state files for calibration; skips calibration warmup if provided. |
| `--test_time_begin`, `--test_time_end` | Validation period (auto-calculated if not provided: 6 months after calibration end, or 6 months before start if future). |
| `--test_warmup_begin`, `--test_warmup_end` | Validation warmup period (auto-calculated: 6 months before validation start). |
| `--test_state_file_dir` | Path to existing state files for validation; skips validation warmup if provided. |
| `--test_eval_start`, `--test_eval_end` | Evaluation window for validation metrics (auto-calculated to match validation period). |
| `--disable_test_run` | Skip validation runs entirely. |
| `--time_step` | EF5 timestep (default `1h`), also forwarded to the USGS downloader. |
| `--model`, `--routing` | EF5 model and routing scheme names written into `[Task Simu]`. Defaults are `CREST` and `KW`. |
| `--ef5_model_dir` | Directory containing the user-defined model (executable at `<dir>/bin/ef5`). |
| `--ef5_executable` | Path to model executable; overrides `--ef5_model_dir` when both given. |
| `--wm`, `--b`, `--im`, `--ke`, `--fc`, `--iwu` | Scalar Crest parameter seeds used as the starting point for candidate generation (override raster-derived defaults). |
| `--under`, `--leaki`, `--th`, `--isu`, `--alpha`, `--beta`, `--alpha0` | KW routing parameter seeds manipulated by the agent per round. |
| `--python_exec`, `--usgs_script_path` | Let you specify which Python binary/script should execute `usgs_gauge_download.py`. |
| `--skip_gauge_download` / `--skip_download` | When present, do not download USGS data; use existing file in `--gauge_outdir` or provide `--gauge_csv_path`. |
| `--n_candidates`, `--n_peaks`, `--max_rounds` | Control the calibration loop breadth, number of hydrograph peaks used for scoring, and max accepted rounds of EF5 runs, respectively. |
| `--objective` | Metric used to accept updates (choices: `nse`, `kge`, `cc`). |
| `--failure_patient` | Stop the calibration loop after this many consecutive non-improving rounds. |
| `--exp_prefix` | Optional prefix prepended to the calibration folder name for experiment grouping. |
| `--model_type` | Optional label appended to the calibration folder name for experiment tracking. |
| `--image_type` | Select which image the LLM sees (`fdc`, `hydrograph`, `noimage`, `noboth`). |
| `--memory-cutoff` | Limit the number of prior rounds included in LLM prompts to reduce context size. |

> 💡 Use `@cali_args.txt` to keep long flag sets tidy; the argparse configuration already enables `fromfile_prefix_chars='@'`.

---

## 🧩 System design at a glance
```text
hydro_cali_main.py
├─ fetches USGS metadata & observations
├─ materializes EF5 control.txt from templates
└─ orchestrates hydrocalib.simulation.TwoStageCalibrationManager
    ├─ hydrocalib.parameters / config → define tunable parameter spaces & guards
    ├─ hydrocalib.peak_events / metrics → score EF5 hydrographs vs. observations
    ├─ hydrocalib.ef5_runner → renders control files, launches EF5 binaries
    ├─ hydrocalib.agents.* → OpenAI-driven candidate proposal helpers
    └─ hydrocalib.plotting → produce round-by-round diagnostics
```

* `download_data.sh` bundles frequently used forcing/PET datasets for quick experiments.
* `usgs_gauge_download.py` is a standalone script you can reuse outside the agent.
* `.env` secrets are loaded via `python-dotenv` (`hydrocalib/agents/utils.py`) before contacting OpenAI’s APIs.

With these pieces, you can trace every calibration round: from `hydro_cali_main.py` resolving assets ➜ `TwoStageCalibrationManager` generating candidate parameters ➜ `ef5_runner` executing EF5 ➜ `calibration_history.json` documenting results.

---

## 📂 Repository map
| Path | Description |
| --- | --- |
| `hydro_cali_main.py` | CLI entry point tying data download, control templating, and calibration orchestration together (standard CREST). |
| `hydro_cali_snow17.py` | Snow17-enabled calibration variant with temperature forcing and 8 calibratable snow parameters. |
| `hydrocalib/` | Library package for calibration logic (agents, EF5 runner, metrics, plotting, simulation managers). |
| `download_data.sh` | Shell helper that fetches sample MRMS/PET/parameter grids into the expected folder layout. |
| `cali_args.txt` | Example argument file for standard CREST calibration. |
| `cali_args_snow17.txt` | Example argument file for Snow17 calibration. |
| `usgs_gauge_download.py` | Utility to pull hourly discharge series from USGS NWIS. |
| `requirements.txt` | Python dependency lock-in for both CLI and agent subsystems. |

## 🌨️ Snow17 calibration

For snow-dominated watersheds, use `hydro_cali_snow17.py` which includes:
- **Temperature forcing** section in control file (`[TEMPForcing TEMP]`)
- **Snow17 parameter set** with 8 calibratable parameters:
  - `uadj` - Wind adjustment factor
  - `mbase` - Base temperature for snowmelt (°C)
  - `mfmax` / `mfmin` - Maximum/minimum melt factors
  - `tipm` - Antecedent temperature index parameter
  - `nmf` - Negative melt factor
  - `plwhc` - Percent liquid water holding capacity
  - `scf` - Snow correction factor

### Usage
```bash
python3 hydro_cali_snow17.py @cali_args_snow17.txt --site_num 08315480
```

All Snow17 parameters have reasonable defaults and are included in calibration bounds (see `hydrocalib/config.py`).

### Snow17 event plotting (melt season)

When running Snow17 calibration, **event plots** (peak hydrograph windows used in round diagnostics and montages) are restricted by default to the **Northern Hemisphere snowmelt season** so that displayed events focus on snowmelt-driven peaks.

- **Default**: Only events whose observed peak falls in months **March–July** (3–7) are plotted. Peak candidates are selected using the **85th percentile** of observed discharge (slightly lower than the standard 90th) to include more melt-season events.
- **`--melt_season_months`**: Comma-separated months treated as melt season (default: `3,4,5,6,7`). Use `=` so the value is parsed correctly from the command line or from `@cali_args` files, e.g. `--melt_season_months=4,5,6` or `--melt_season_months=2,3,4,5,6`.
- **`--plot_all_events`**: Disable melt-season filtering and plot all detected peak events (same behavior as non-Snow17 runs).

Logic lives in `hydrocalib/plotting_snow17.py`; the calibration manager uses it automatically when `hydro_cali_snow17.py` sets melt-season plotting mode.

---

## 🆕 Recent Improvements

### 1. Auto-Calculation of Test/Validation Period

Test/validation times are now **automatically calculated** if not explicitly specified:

**Default behavior:**
- **Preferred**: 6 months after calibration end (if not in the future)
- **Fallback**: 6 months before calibration start (if preferred option would be beyond present day)
- **Duration**: Same as calibration period
- **Gap**: 6-month separation ensures temporal independence

**Example (automatic):**
```bash
python hydro_cali_snow17.py \
  --time_begin 201801010000 \
  --time_end 201912312300
  # Validation period auto-calculated!
  # → 202007010000 to 202206302300 (2 years, 6 months after calibration)
```

**Manual override (if needed):**
```bash
python hydro_cali_snow17.py \
  --time_begin 201801010000 \
  --time_end 201912312300 \
  --test_time_begin 202101010000 \
  --test_time_end 202112312300
```

### 2. Test State Files Support

Skip test/validation warmup by providing pre-computed state files:

```bash
python hydro_cali_snow17.py \
  --time_begin 201801010000 \
  --time_end 201912312300 \
  --test_state_file_dir /path/to/your/state/files
```

**Benefits:**
- ⚡ **Faster**: Skip 6-month warmup when you have appropriate state files
- 🔄 **Reusable**: Use states from previous runs
- 🎯 **Flexible**: Control exactly which states are used for validation

**Note:** This is independent from `--state_file_dir` (which skips calibration warmup). You can use both:

```bash
python hydro_cali_snow17.py \
  --time_begin 201801010000 \
  --time_end 201912312300 \
  --state_file_dir /path/to/calibration/states \      # Skip calibration warmup
  --test_state_file_dir /path/to/validation/states   # Skip validation warmup
```

### 3. Enhanced Test Configuration Arguments

All test/validation arguments are now optional with smart defaults:

| Argument | Auto-Calculated When Not Provided |
|----------|-----------------------------------|
| `--test_time_begin` | 6 months after calibration end (or 6 months before if future) |
| `--test_time_end` | `test_time_begin + calibration_duration` |
| `--test_warmup_begin` | 6 months before `test_time_begin` |
| `--test_warmup_end` | Same as `test_time_begin` |
| `--test_eval_start` | Same as `test_time_begin` |
| `--test_eval_end` | Same as `test_time_end` |
| `--test_state_file_dir` | None (runs warmup normally) |

### 4. Snow17 melt-season event plotting and peak selection

When using `hydro_cali_snow17.py`:

- **Event plots** (round-by-round peak windows and montages) are limited by default to events during the **Northern Hemisphere snowmelt season** (months 3–7, configurable via `--melt_season_months`). Use `--plot_all_events` to plot all detected peaks instead.
- **Peak candidate threshold** for event selection uses the **85th percentile** of observed discharge (vs. 90th for non-Snow17), so more melt-season peaks are considered. Event definition and window expansion are unchanged; only the percentile used to pick candidates is lowered for Snow17.

See the [Snow17 event plotting](#snow17-event-plotting-melt-season) subsection above for CLI flags.

### 5. Bug Fixes

**Fixed:** Test/validation control files now correctly apply time overrides. Previously, test control files retained calibration times instead of using validation-specific times specified via command-line arguments.

**What was fixed:**
- Improved task block pattern matching in control file generation
- Test control files (`controls/*/test/control.txt`) now properly reflect `--test_time_begin/end` values
- Validation warmup and simulation periods are now correctly isolated from calibration settings

For more details, see:
- `CONTROL_FILE_ISSUE_SUMMARY.md` - Technical details on the control file fix
- `VALIDATION_PERIOD_AUTO_CALC.md` - Auto-calculation logic explanation
- `TEST_STATE_FILES_FEATURE.md` - Test state files feature guide

Happy calibrating!
