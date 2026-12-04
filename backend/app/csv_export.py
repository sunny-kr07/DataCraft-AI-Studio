from __future__ import annotations

import io
import re

import pandas as pd

FORMULA_PREFIX = re.compile(r"^[\t\r\n ]*[=+\-@]")


def export_active_csv(frame: pd.DataFrame) -> bytes:
    safe_frame = frame.copy()
    for column in safe_frame.select_dtypes(include=["object", "string"]).columns:
        safe_frame[column] = safe_frame[column].map(
            lambda value: (
                f"'{value}"
                if isinstance(value, str) and FORMULA_PREFIX.match(value)
                else value
            )
        )
    output = io.StringIO(newline="")
    safe_frame.to_csv(output, index=False, lineterminator="\r\n")
    return output.getvalue().encode("utf-8")
