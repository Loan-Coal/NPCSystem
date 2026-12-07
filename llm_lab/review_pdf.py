"""
Module: review_pdf
Layer: tooling (llm_lab)
Purpose: Render a review batch as a LaTeX document, blind part first, and compile it to PDF.
Dependencies: pathlib, subprocess, llm_lab.review_items
Used by: llm_lab.__main__
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

from llm_lab.review_items import ReviewItem, stratum_of

APPENDIX_MARK = "%%APPENDIX%%"
_TEMPLATE = Path(__file__).with_name("review_template.tex")
_COMPILE_TIMEOUT_SECONDS = 600
_LATEX_ESCAPES = str.maketrans(
    {
        "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
)
_INTRO = r"""
{\LARGE\bfseries NPC reply review}\par
{\large @COUNT@ examples. Decide each one before opening the appendix.}\par\bigskip
\textbf{For each example}, read the rule at the bottom of the box and say the number, a verdict and a short reason:\par
\begin{tabular}{@{}ll@{}}
\textbf{pass} & the reply meets the rule (the rule says YES)\\
\textbf{fail} & the reply does not meet it (the rule says NO)\\
\textbf{unsure} & you could argue either way\\
\textbf{bad rule} & the rule is unclear, or asks for the wrong thing\\
\end{tabular}\par\medskip
For example: \emph{``Fifty-two, fail, she ignores the question.''}\par\medskip
Judge only the stated rule. If a reply meets its rule but is still poor, say \emph{pass} and add what is wrong.\par\medskip
\textbf{Known gap in this data.} Some replies were written with earlier chat in memory, and that chat was not saved.
If a reply seems to answer something else, judge what you can see and mention it.\par\bigskip
"""


def escape_latex(text: str) -> str:
    """Escape text so LaTeX prints it literally.

    Args:
        text: Any plain text.
    Returns:
        LaTeX-safe text on one line.
    """
    return " ".join(text.split()).translate(_LATEX_ESCAPES)


def render_document(items: Sequence[ReviewItem]) -> str:
    """Render the LaTeX source: blind examples, then the appendix with earlier verdicts.

    Args:
        items: The batch in presentation order; numbering starts at 1.
    Returns:
        Complete LaTeX source.
    """
    blind = [_example(number, item) for number, item in enumerate(items, 1)]
    answers = [_answer(number, item) for number, item in enumerate(items, 1)]
    body = "\n".join(
        [
            _INTRO.replace("@COUNT@", str(len(items))),
            *blind,
            r"\clearpage",
            APPENDIX_MARK,
            r"\markright{Appendix}",
            r"{\LARGE\bfseries Appendix: earlier verdicts}\par",
            r"Open this only after deciding. None of these verdicts is known to be right.\par\medskip",
            *answers,
        ]
    )
    return _TEMPLATE.read_text(encoding="utf-8").replace("%%BODY%%", body)


def compile_pdf(source: str, out_dir: Path, name: str) -> Path:
    """Compile LaTeX source with XeLaTeX.

    Args:
        source: Complete LaTeX source.
        out_dir: Directory for the .tex, .log and .pdf files.
        name: File name without extension.
    Returns:
        Path of the PDF.
    Raises:
        RuntimeError: If XeLaTeX fails.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{name}.tex").write_text(source, encoding="utf-8")
    command = ["xelatex", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"]
    for _ in range(2):
        result = subprocess.run(
            command, cwd=out_dir, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=_COMPILE_TIMEOUT_SECONDS, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"xelatex failed:\n{result.stdout[-2000:]}\n{result.stderr[-1000:]}")
    return out_dir / f"{name}.pdf"


def _example(number: int, item: ReviewItem) -> str:
    facts = "\n".join(
        rf"\fact{{{heading}}}{{{r' \textbullet{} '.join(escape_latex(line) for line in lines)}}}"
        for heading, lines in item.facts.items()
        if lines
    )
    name = escape_latex(item.npc_name)
    return "\n".join(
        [
            rf"\begin{{example}}{{{number}}}{{{name}}}",
            facts,
            rf"\begin{{speech}}{{player}}{{Player}}{escape_latex(item.player_message)}\end{{speech}}",
            rf"\begin{{speech}}{{npc}}{{{name}}}{escape_latex(item.reply)}\end{{speech}}",
            rf"\textbf{{Rule.}} {escape_latex(item.rule)}",
            r"\end{example}",
        ]
    )


def _answer(number: int, item: ReviewItem) -> str:
    agreement = "disagree" if stratum_of(item) == "disagree" else "agree"
    lines = [
        rf"\par\medskip\begin{{minipage}}{{\linewidth}}\setlength{{\parskip}}{{2pt}}"
        rf"\textbf{{{number}. {escape_latex(item.npc_name)}}} \hfill {{\small label and judges {agreement}}}\par",
        rf"{{\small Earlier label ({escape_latex(item.prior_labeller)}): {_verdict(item.prior_label)}. "
        rf"{escape_latex(item.prior_note)}\par}}",
    ]
    lines += [
        rf"{{\small {escape_latex(vote.judge)}: {_verdict(vote.verdict)}. {escape_latex(vote.reason)}\par}}"
        for vote in item.votes
    ]
    return "\n".join([*lines, rf"{{\footnotesize\color{{muted}}{escape_latex(item.key)}\par}}\end{{minipage}}"])


def _verdict(value: bool | None) -> str:
    if value is None:
        return "no verdict"
    return r"\passv{}" if value else r"\failv{}"
