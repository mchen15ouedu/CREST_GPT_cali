"""
Upload local files in a loop to OpenAI; extract literature metadata into a structured DataFrame.

Extraction fields: file name, publishing year, title, author institution country,
category (flash flood concept/modeling/database/applications/other), model name (if B/D),
and flash flood definition (duration, peak, rise of peak) when stated.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, List, Optional

# Bootstrap: print before heavy imports so we see output if script is run
if __name__ == "__main__":
    print("file_analysis_agent: loading...", flush=True)

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

# Load .env from script directory so it works when run from another cwd
_load_dir = Path(__file__).resolve().parent
load_dotenv(_load_dir / ".env")

# -----------------------------------------------------------------------------
# Config (edit these paths)
# -----------------------------------------------------------------------------
DEFAULT_MODEL = "gpt-5"

# Directory containing PDF/TXT/MD literature files
INPUT_DIR = Path(r"C:\Users\chenm\Documents\OU_Project\flood_paper\Reference")

# Output CSV path
OUTPUT_PATH = Path(r"C:\Users\chenm\Documents\OU_Project\flood_paper\literature_summary.csv")

# DataFrame columns in order (matches extraction schema)
LITERATURE_DF_COLUMNS = [
    "file_name",
    "publishing_year",
    "title",
    "origin_country_author_institution",
    "category",
    "model_name",
    "flash_flood_definition_duration",
    "flash_flood_definition_peak",
    "flash_flood_definition_rise_of_peak",
]

LITERATURE_EXTRACTION_PROMPT = """Extract the following information from this academic paper. Return ONLY a single JSON object, no other text.

Categories (choose exactly one letter):
- A: Flash flood concept and definition
- B: Flash flood modeling
- C: Flash flood database
- D: Flash flood model applications
- E: Everything else

Use this exact JSON structure (use null for missing values; use empty string "" only when the field is not applicable, e.g. model_name when category is not B or D):

{
  "publishing_year": null,
  "title": "",
  "origin_country_author_institution": "",
  "category": "A",
  "model_name": "",
  "flash_flood_definition_duration": "",
  "flash_flood_definition_peak": "",
  "flash_flood_definition_rise_of_peak": ""
}

Rules:
1. publishing_year: 4-digit year when the paper was published (integer or string).
2. title: Full title of the paper.
3. origin_country_author_institution: Country of the institution(s) of the author(s). If multiple countries, list them (e.g. "USA; Germany").
4. category: Exactly one of A, B, C, D, E as defined above.
5. model_name: Name(s) of the hydrological/flood model used. Only fill if category is B or D; otherwise "".
6. If the paper explicitly defines flash flood in terms of flood duration, flood peak, or rise of peak, quote or paraphrase briefly in the three definition fields. Otherwise leave them "".
"""


_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}", re.M)


def _extract_json_block(text: str) -> dict[str, Any]:
    """Extract first JSON object from model output."""
    match = _JSON_BLOCK_RE.search(text)
    if not match:
        raise ValueError("No JSON object found in response")
    return json.loads(match.group(0))


def parse_extraction_output(output_text: Optional[str], file_name: str) -> dict[str, Any]:
    """
    Parse model output into one row with LITERATURE_DF_COLUMNS.
    Fills file_name; other keys come from parsed JSON or empty string / null.
    """
    row = {col: None for col in LITERATURE_DF_COLUMNS}
    row["file_name"] = file_name
    if not output_text or not output_text.strip():
        return row
    try:
        data = _extract_json_block(output_text)
    except (ValueError, json.JSONDecodeError):
        return row
    year = data.get("publishing_year")
    if year is not None and str(year).strip():
        try:
            row["publishing_year"] = int(float(year))
        except (TypeError, ValueError):
            row["publishing_year"] = None
    row["title"] = _str_or_empty(data.get("title"))
    row["origin_country_author_institution"] = _str_or_empty(data.get("origin_country_author_institution"))
    row["category"] = _str_or_empty(data.get("category")).upper() or None
    if row["category"] and row["category"] not in "ABCDE":
        row["category"] = "E"
    row["model_name"] = _str_or_empty(data.get("model_name"))
    row["flash_flood_definition_duration"] = _str_or_empty(data.get("flash_flood_definition_duration"))
    row["flash_flood_definition_peak"] = _str_or_empty(data.get("flash_flood_definition_peak"))
    row["flash_flood_definition_rise_of_peak"] = _str_or_empty(data.get("flash_flood_definition_rise_of_peak"))
    return row


def _str_or_empty(x: Any) -> str:
    if x is None:
        return ""
    s = str(x).strip()
    return s if s else ""


def get_client() -> OpenAI:
    """OpenAI client (uses OPENAI_API_KEY from env / .env)."""
    return OpenAI()


def upload_file(client: OpenAI, path: str | Path, purpose: str = "user_data") -> str:
    """Upload a single file; returns file_id."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Not a file: {path}")
    with open(path, "rb") as f:
        uploaded = client.files.create(file=f, purpose=purpose)
    return uploaded.id


def analyze_file(
    client: OpenAI,
    file_path: str | Path,
    *,
    model: str = DEFAULT_MODEL,
    prompt: Optional[str] = None,
    file_id: Optional[str] = None,
) -> dict[str, Any]:
    """
    Upload a file (if file_id not provided), send it to the model for extraction, return result dict.

    Returns dict with: file_path, file_name, file_id, output_text, prompt_used, error (if any).
    """
    path = Path(file_path)
    prompt = prompt or LITERATURE_EXTRACTION_PROMPT
    result: dict[str, Any] = {
        "file_path": str(path.resolve()),
        "file_name": path.name,
        "file_id": None,
        "output_text": None,
        "prompt_used": prompt,
        "error": None,
    }

    try:
        if file_id is None:
            result["file_id"] = upload_file(client, path)
        else:
            result["file_id"] = file_id

        resp = client.responses.create(
            model=model,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_file", "file_id": result["file_id"]},
                        {"type": "input_text", "text": prompt},
                    ],
                }
            ],
        )
        result["output_text"] = getattr(resp, "output_text", None) or (
            resp.output[0].content[0].text if getattr(resp, "output", None) else str(resp)
        )
    except Exception as e:
        result["error"] = str(e)
    return result


def results_to_dataframes(
    results: List[dict[str, Any]],
) -> dict[str, pd.DataFrame]:
    """
    Build literature DataFrame from extraction results.

    - "literature": one row per file with columns file_name, publishing_year, title,
      origin_country_author_institution, category, model_name,
      flash_flood_definition_duration, flash_flood_definition_peak, flash_flood_definition_rise_of_peak,
      and optional "error" for API/parse failures.
    - "errors": subset of rows where error is not null (same columns).
    """
    rows: List[dict[str, Any]] = []
    for r in results:
        file_name = r.get("file_name") or ""
        if r.get("error"):
            row = {col: None for col in LITERATURE_DF_COLUMNS}
            row["file_name"] = file_name
            row["error"] = r["error"]
            rows.append(row)
            continue
        row = parse_extraction_output(r.get("output_text"), file_name)
        row["error"] = None
        rows.append(row)

    literature = pd.DataFrame(rows, columns=LITERATURE_DF_COLUMNS + ["error"])
    errors = literature[literature["error"].notna()].copy() if "error" in literature.columns else pd.DataFrame()
    return {
        "literature": literature,
        "errors": errors,
    }


def run_analysis_loop(
    paths: Iterable[str | Path],
    *,
    model: str = DEFAULT_MODEL,
    prompt: Optional[str] = None,
    client: Optional[OpenAI] = None,
) -> tuple[List[dict[str, Any]], dict[str, pd.DataFrame]]:
    """
    For each path: upload file -> extract literature fields -> collect result. Return raw results and DataFrames.
    """
    client = client or get_client()
    prompt = prompt or LITERATURE_EXTRACTION_PROMPT
    results: List[dict[str, Any]] = []

    for path in paths:
        path = Path(path)
        if not path.is_file():
            results.append({
                "file_path": str(path.resolve()),
                "file_name": path.name,
                "file_id": None,
                "output_text": None,
                "prompt_used": prompt,
                "error": "Not a file or does not exist",
            })
            continue
        print(f"Analyzing: {path.name}")
        result = analyze_file(client, path, model=model, prompt=prompt)
        results.append(result)
        if result["error"]:
            print(f"  Error: {result['error']}")
        else:
            print(f"  OK ({len(result['output_text'] or '')} chars)")

    dfs = results_to_dataframes(results)
    return results, dfs


def collect_files_from_dir(directory: str | Path) -> List[Path]:
    """Collect PDF, TXT, and MD files from a directory (non-recursive)."""
    directory = Path(directory).resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    paths: List[Path] = []
    for ext in ("*.pdf", "*.txt", "*.md"):
        paths.extend(directory.glob(ext))
    return sorted(paths)


def main() -> None:
    """Extract literature metadata from all files in INPUT_DIR; write CSV to OUTPUT_PATH."""

    def log(msg: str) -> None:
        print(msg, flush=True)

    log("Script started.")
    try:
        input_dir = Path(INPUT_DIR).resolve()
        output_path = Path(OUTPUT_PATH).resolve()
        log(f"Input directory:  {input_dir}")
        log(f"Output CSV:       {output_path}")
        if not input_dir.exists():
            log(f"ERROR: Input directory does not exist: {input_dir}")
            return
        if not input_dir.is_dir():
            log(f"ERROR: Input path is not a directory: {input_dir}")
            return

        output_path.parent.mkdir(parents=True, exist_ok=True)
        paths = collect_files_from_dir(input_dir)
        if not paths:
            log(f"No PDF, TXT, or MD files found in {input_dir}.")
            return

        log(f"Found {len(paths)} file(s). Extracting (this may take a while)...")
        results, dfs = run_analysis_loop(paths)

        log("\n--- Literature table ---")
        print(dfs["literature"].to_string(), flush=True)

        if not dfs["errors"].empty:
            log("\n--- Rows with errors ---")
            print(dfs["errors"].to_string(), flush=True)

        dfs["literature"].to_csv(output_path, index=False, encoding="utf-8")
        log(f"\nCSV saved to {output_path}")
    except Exception as e:
        log(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    print("file_analysis_agent: starting main()...", flush=True)
    main()
    print("file_analysis_agent: done.", flush=True)
