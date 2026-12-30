"""
strip_notebook_outputs.py — Git "clean" filter that keeps notebook audio out of version control
===============================================================================================
The walkthrough notebook embeds its audio players (about 29 MB) in the cell outputs. This filter
removes outputs from the copy git stores; the notebook in your folder is not changed.

Enable it once per clone, from the project root (.gitattributes already points *.ipynb to it):
    git config filter.strip-notebook.clean "python3 code/strip_notebook_outputs.py"
    git config filter.strip-notebook.smudge cat
    git config filter.strip-notebook.required true
"""

import json
import sys


def strip_outputs(nb):
    """Clear outputs and execution counts of every code cell, in place."""
    for cell in nb.get("cells", []):
        if cell.get("cell_type") == "code":
            cell["outputs"] = []
            cell["execution_count"] = None
    return nb


if __name__ == "__main__":
    notebook = strip_outputs(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    text = json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8"))
