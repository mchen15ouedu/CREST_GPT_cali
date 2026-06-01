"""
Analyze only files listed in paper_analysis.csv first column and append
"model_application_country" as a new column.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, List, Optional

if __name__ == "__main__":
    print("paper_add_analysis: loading...", flush=True)

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

_load_dir = Path(__file__).resolve().parent
load_dotenv(_load_dir / ".env")

# -----------------------------------------------------------------------------
# Config (edit these paths)
# -----------------------------------------------------------------------------
DEFAULT_MODEL = "gpt-5.4"

INPUT_DIR = Path(r"C:\path\to\your\literature\folder")
ANALYSIS_CSV_PATH = Path(r"C:\path\to\your\output\paper_analysis.csv")

NEW_COLUMN = "model_application_country"
ERROR_COLUMN = "model_application_country_error"

EXTRACTION_PROMPT = """Extract one item from this academic paper. Return ONLY a single JSON object and no other text.

IMPORTANT:
- The answer MUST come ONLY from this uploaded input paper.
- Do NOT use external knowledge or other papers.
- Do NOT report author affiliation country; report where the model was applied.
- If not stated in the paper, return "".

Return exactly this JSON:
{
  "model_application_country": ""
}

Rule:
- model_application_country: List the country/countries of the model application area in this paper (example events, case-study locations, or general study area where the model is applied). Use "; " between multiple countries. Add page/line reference at the end of the answer.
"""


def get_client() -> OpenAI:
    return OpenAI()


def upload_file(client: OpenAI, path: str | Path, purpose: str = "user_data") -> str:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Not a file: {p}")
    with open(p, "rb") as f:
        uploaded = client.files.create(file=f, purpose=purpose)
    return uploaded.id


def analyze_file(
    client: OpenAI,
    file_path: str | Path,
    *,
    model: str = DEFAULT_MODEL,
    prompt: str = EXTRACTION_PROMPT,
) -> dict[str, Any]:
    p = Path(file_path)
    result: dict[str, Any] = {
        "file_name": p.name,
        "value": "",
        "error": None,
    }
    try:
        file_id = upload_file(client, p)
        resp = client.responses.create(
            model=model,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_file", "file_id": file_id},
                        {"type": "input_text", "text": prompt},
                    ],
                }
            ],
        )
        output_text = getattr(resp, "output_text", None)
        if not output_text:
            output_text = str(resp) if resp is not None else ""
        data = json.loads(output_text)
        result["value"] = str(data.get(NEW_COLUMN, "") or "").strip()
    except Exception as e:
        result["error"] = str(e)
    return result


def _resolve_file_from_first_col(name_or_path: Any, input_dir: Path) -> Optional[Path]:
    raw = str(name_or_path or "").strip()
    if not raw:
        return None
    p = Path(raw)
    if p.is_file():
        return p.resolve()
    candidate = (input_dir / raw).resolve()
    if candidate.is_file():
        return candidate
    return None


def main() -> None:
    def log(msg: str) -> None:
        print(msg, flush=True)

    log("paper_add_analysis: started.")
    try:
        input_dir = INPUT_DIR.resolve()
        csv_path = ANALYSIS_CSV_PATH.resolve()
        log(f"Input directory:  {input_dir}")
        log(f"Input CSV:        {csv_path}")

        if not input_dir.is_dir():
            log(f"ERROR: Input directory not found: {input_dir}")
            return
        if not csv_path.is_file():
            log(f"ERROR: CSV file not found: {csv_path}")
            return

        df = pd.read_csv(csv_path)
        if df.shape[1] == 0:
            log("ERROR: CSV has no columns.")
            return

        first_col = df.columns[0]
        file_targets: List[Optional[Path]] = [
            _resolve_file_from_first_col(v, input_dir) for v in df[first_col].tolist()
        ]

        client = get_client()
        values: List[str] = []
        errors: List[str] = []
        analyzed = 0
        for p in file_targets:
            if p is None:
                values.append("")
                errors.append("File not found from first-column value")
                continue
            log(f"Analyzing: {p.name}")
            r = analyze_file(client, p)
            values.append(r["value"] if not r["error"] else "")
            errors.append(r["error"] or "")
            analyzed += 1

        df[NEW_COLUMN] = values
        if any(errors):
            df[ERROR_COLUMN] = errors

        df.to_csv(csv_path, index=False, encoding="utf-8")
        log(f"Updated CSV saved: {csv_path}")
        log(f"Rows processed from first column: {len(file_targets)} (analyzed files: {analyzed})")
    except Exception as e:
        log(f"ERROR: {e}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    print("paper_add_analysis: starting main()...", flush=True)
    main()
    print("paper_add_analysis: done.", flush=True)
