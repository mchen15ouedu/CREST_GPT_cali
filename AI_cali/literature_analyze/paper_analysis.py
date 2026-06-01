"""
Upload papers in a folder to OpenAI; extract metadata, model type, pros/cons, and flash-flood usage.

Extraction: publishing year, title, origin country, DOI, model name, model category (A–E),
advantages/disadvantages, flash flood interpretation/usage, whether "flashiness" is mentioned,
flash flood modeling resolution, and paper summary. All content must be from the input file only.
"""

from __future__ import annotations

import json
import re
import sys
import traceback
from pathlib import Path
from typing import Any, Iterable, List, Optional

# Bootstrap: print before heavy imports so we see output if script is run
if __name__ == "__main__":
    print("paper_analysis: loading...", flush=True)

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

_load_dir = Path(__file__).resolve().parent
load_dotenv(_load_dir / ".env")

# -----------------------------------------------------------------------------
# Config (edit these paths)
# -----------------------------------------------------------------------------
DEFAULT_MODEL = "gpt-5.4-pro"

INPUT_DIR = Path(r"C:\path\to\your\literature\folder")
OUTPUT_PATH = Path(r"C:\path\to\your\output\paper_analysis.csv")

# DataFrame columns (matches extraction schema)
PAPER_DF_COLUMNS = [
    "file_name",
    "publishing_year",
    "leading_author",
    "title",
    "origin_country_author_institution",
    "doi_link",
    "model_name",
    "model_category",
    "model_advantages",
    "model_disadvantages",
    "flash_flood_interpretation_usage",
    "mentions_flashiness",
    "flash_flood_model_resolution",
    "paper_summary"
]   

# Model categories (standard hydrological/modeling taxonomy)
# A: data model (statistical/data-driven)
# B: machine learning model (newer technology)
# C: physical hydrological model 1D
# D: physical model 2D/3D
# E: lumped hydrological model (conceptual, catchment-scale)
PAPER_EXTRACTION_PROMPT = """Extract the following information from this academic paper. Return ONLY a single JSON object, no other text.

IMPORTANT: All extracted information and summarized content MUST come ONLY from the uploaded input file (this paper). Do not use other papers, or assumptions. If something is not stated in the paper, use null or "" as appropriate.

Model categories (choose exactly one letter based on the paper and standard taxonomy):
- A: Data model (statistical, data-driven, or empirical; not process-based physics).
- B: Machine learning model (ML/AI, neural networks, data-driven newer technology).
- C: Physical hydrological model, 1 dimension (1D flow routing or channel flow).
- D: Physical model, 2D or 3D (distributed, spatially explicit 2D/3D physics).
- E: Lumped hydrological model (conceptual, catchment-scale "bucket" or storage models).

Use this exact JSON structure (use null for missing; use "" for not applicable):

{
  "publishing_year": null,
  "leading_author": "",
  "title": "",
  "origin_country_author_institution": "",
  "doi_link": "",
  "model_name": "",
  "model_category": "A",
  "model_advantages": "",
  "model_disadvantages": "",
  "flash_flood_interpretation_usage": "",
  "mentions_flashiness": "",
  "flash_flood_model_resolution": "",
  "paper_summary": ""
}

Rules:
1. publishing_year: 4-digit year (integer or string).
2. leading_author: The name of the leading author of the paper.
3. title: Full title of the paper.
4. origin_country_author_institution: Country of the author(s) institution(s). Multiple: "USA; Germany".
5. doi_link: DOI URL or identifier if given in the paper (e.g. https://doi.org/... or 10.1234/...). If not given, leave as "".
6. model_name: Name(s) of the hydrological/flood model used in the paper. If not given, leave as "". But try your best to infer the model name from the paper.
7. model_category: Exactly one of A, B, C, D, E as defined above. Infer from the paper and from standard model classifications (data vs ML vs 1D physical vs 2D/3D physical vs lumped/conceptual).
8. model_advantages: What the paper states or implies as advantages of using this model (in this study).
9. model_disadvantages: What the paper states or implies as limitations/disadvantages of using this model. If the paper doesn't mention any limitations/disadvantages, look for papers that address the disadvantages of this model and leave the paper citation and doi link.
10. flash_flood_interpretation_usage: How the model results were interpreted as "flash flood", or how the model was used specifically for flash flood cases in the paper (criteria, thresholds, application context).
11. mentions_flashiness: Whether the paper mentions the concept of "flashiness" (e.g. flashiness index, flashiness metric). Use "Yes" with a brief note if mentioned, "No" if not, or "" if unclear. Base this only on the uploaded paper.
12. flash_flood_model_resolution: The resolution of the flash flood modeling as stated in the paper (e.g. spatial resolution: grid size or scale; temporal resolution: timestep or duration). If not stated, leave as "".
13. paper_summary: A short summary of the paper. Must be based ONLY on the content of the uploaded input file.
14. For rules 6-12, write down the page and line number where you found the information in the paper at the end of each answer.
"""

_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}", re.M)


def _extract_json_block(text: str) -> dict[str, Any]:
    match = _JSON_BLOCK_RE.search(text)
    if not match:
        raise ValueError("No JSON object found in response")
    return json.loads(match.group(0))


def _str_or_empty(x: Any) -> str:
    if x is None:
        return ""
    s = str(x).strip()
    return s if s else ""


def parse_extraction_output(output_text: Optional[str], file_name: str) -> dict[str, Any]:
    """Parse model output into one row with PAPER_DF_COLUMNS."""
    row = {col: None for col in PAPER_DF_COLUMNS}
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
    row["leading_author"] = _str_or_empty(data.get("leading_author"))
    row["origin_country_author_institution"] = _str_or_empty(data.get("origin_country_author_institution"))
    row["doi_link"] = _str_or_empty(data.get("doi_link"))
    row["model_name"] = _str_or_empty(data.get("model_name"))
    cat = _str_or_empty(data.get("model_category")).upper()
    row["model_category"] = cat if cat in "ABCDE" else None
    row["model_advantages"] = _str_or_empty(data.get("model_advantages"))
    row["model_disadvantages"] = _str_or_empty(data.get("model_disadvantages"))
    row["flash_flood_interpretation_usage"] = _str_or_empty(data.get("flash_flood_interpretation_usage"))
    row["mentions_flashiness"] = _str_or_empty(data.get("mentions_flashiness"))
    row["flash_flood_model_resolution"] = _str_or_empty(data.get("flash_flood_model_resolution"))
    row["paper_summary"] = _str_or_empty(data.get("paper_summary"))
    return row


def get_client() -> OpenAI:
    return OpenAI()


def upload_file(client: OpenAI, path: str | Path, purpose: str = "user_data") -> str:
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
    path = Path(file_path)
    prompt = prompt or PAPER_EXTRACTION_PROMPT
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
        ot = getattr(resp, "output_text", None)
        if ot:
            result["output_text"] = ot
        elif getattr(resp, "output", None) and resp.output:
            content = getattr(resp.output[0], "content", None) or []
            if content and getattr(content[0], "text", None):
                result["output_text"] = content[0].text
            else:
                result["output_text"] = str(resp)
        else:
            result["output_text"] = str(resp) if resp is not None else None
    except Exception as e:
        result["error"] = str(e)
    return result


def results_to_dataframes(results: List[dict[str, Any]]) -> dict[str, pd.DataFrame]:
    rows: List[dict[str, Any]] = []
    for r in results:
        file_name = r.get("file_name") or ""
        if r.get("error"):
            row = {col: None for col in PAPER_DF_COLUMNS}
            row["file_name"] = file_name
            row["error"] = r["error"]
            rows.append(row)
            continue
        row = parse_extraction_output(r.get("output_text"), file_name)
        row["error"] = None
        rows.append(row)
    df = pd.DataFrame(rows, columns=PAPER_DF_COLUMNS + ["error"])
    errors = df[df["error"].notna()].copy() if "error" in df.columns else pd.DataFrame()
    return {"papers": df, "errors": errors}


def run_analysis_loop(
    paths: Iterable[str | Path],
    *,
    model: str = DEFAULT_MODEL,
    prompt: Optional[str] = None,
    client: Optional[OpenAI] = None,
) -> tuple[List[dict[str, Any]], dict[str, pd.DataFrame]]:
    client = client or get_client()
    prompt = prompt or PAPER_EXTRACTION_PROMPT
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
        print(f"Analyzing: {path.name}", flush=True)
        result = analyze_file(client, path, model=model, prompt=prompt)
        results.append(result)
        if result["error"]:
            print(f"  Error: {result['error']}", flush=True)
        else:
            print(f"  OK ({len(result['output_text'] or '')} chars)", flush=True)
    dfs = results_to_dataframes(results)
    return results, dfs


def collect_files_from_dir(directory: str | Path) -> List[Path]:
    directory = Path(directory).resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    paths: List[Path] = []
    for ext in ("*.pdf", "*.txt", "*.md"):
        paths.extend(directory.glob(ext))
    return sorted(paths)


def main() -> None:
    def log(msg: str) -> None:
        print(msg, flush=True)

    log("paper_analysis: started.")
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
        log("\n--- Paper analysis table ---")
        print(dfs["papers"].to_string(), flush=True)
        if not dfs["errors"].empty:
            log("\n--- Rows with errors ---")
            print(dfs["errors"].to_string(), flush=True)
        dfs["papers"].to_csv(output_path, index=False, encoding="utf-8")
        log(f"\nCSV saved to {output_path}")
    except Exception as e:
        log(f"ERROR: {e}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    print("paper_analysis: starting main()...", flush=True)
    main()
    print("paper_analysis: done.", flush=True)
