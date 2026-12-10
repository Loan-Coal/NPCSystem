"""
Module: review_pdf
Layer: tooling (llm_lab)
Purpose: Render a review batch as a LaTeX document, blind part first, and compile it to PDF.
Dependencies: pathlib, subprocess, yaml, llm_lab.review_items
Used by: llm_lab.__main__, llm_lab.training.__main__
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml

from llm_lab.review_items import ReviewItem, stratum_of

APPENDIX_MARK = "%%APPENDIX%%"
_POINTS: list[str] = yaml.safe_load(
    (Path(__file__).parent / "prompts" / "good_reply_v1.yaml").read_text(encoding="utf-8")
)["points"]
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
\textbf{A good reply} does all of this. If it is only partly good, it is a fail.\par
@POINTS@\par\medskip
\textbf{For each example}, say the number, then \textbf{pass}, \textbf{fail} or \textbf{unsure}, and what is wrong.
For example: \emph{``Fifty-two, fail, she ignores the question.''}\par\medskip
Each box first lists what the NPC was told. A name, number, event or accusation that is not there was made up.\par\bigskip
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
    points = r"\par ".join(rf"\textbullet{{}} {escape_latex(point)}" for point in _POINTS)
    blind = [
        example_box(number, item.npc_name, item.facts, item.player_message, item.reply)
        for number, item in enumerate(items, 1)
    ]
    answers = [_answer(number, item) for number, item in enumerate(items, 1)]
    body = "\n".join(
        [
            _INTRO.replace("@COUNT@", str(len(items))).replace("@POINTS@", points),
            *blind,
            r"\clearpage",
            APPENDIX_MARK,
            r"\markright{Appendix}",
            r"{\LARGE\bfseries Appendix: earlier verdicts}\par",
            r"Open this only after deciding. None of these verdicts is known to be right.\par\medskip",
            *answers,
        ]
    )
    return fill_template(body)


def fill_template(body: str) -> str:
    """Put a document body into the shared LaTeX template.

    Args:
        body: LaTeX source between begin and end of the document.
    Returns:
        Complete LaTeX source.
    """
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


def example_box(
    number: int | str, npc_name: str, facts: Mapping[str, Sequence[str]], player_message: str, reply: str, *,
    notes: Sequence[str] = (),
) -> str:
    """Render one numbered example: what the NPC knows, the player's line and the reply.

    Args:
        number: Number or id the reviewer uses.
        npc_name: Shown in the title and above the reply.
        facts: Heading to lines; empty headings are left out.
        player_message: The player's line.
        reply: The NPC's reply.
        notes: Paragraphs of small print under the reply.
    Returns:
        LaTeX source of the box.
    """
    lines = [
        rf"\fact{{{escape_latex(heading)}}}{{{r' \textbullet{} '.join(escape_latex(line) for line in values)}}}"
        for heading, values in facts.items()
        if values
    ]
    name = escape_latex(npc_name)
    small = [rf"{{\small\color{{muted}}{escape_latex(note)}\par}}" for note in notes]
    return "\n".join(
        [
            rf"\begin{{example}}{{{number}}}{{{name}}}",
            *lines,
            rf"\begin{{speech}}{{player}}{{Player}}{escape_latex(player_message)}\end{{speech}}",
            rf"\begin{{speech}}{{npc}}{{{name}}}{escape_latex(reply)}\end{{speech}}",
            *small,
            r"\end{example}",
        ]
    )


def _answer(number: int, item: ReviewItem) -> str:
    agreement = ""
    if item.votes:
        agreement = "label and judges " + ("disagree" if stratum_of(item) == "disagree" else "agree")
    lines = [
        rf"\par\medskip\begin{{minipage}}{{\linewidth}}\setlength{{\parskip}}{{2pt}}"
        rf"\textbf{{{number}. {escape_latex(item.npc_name)}}} \hfill {{\small {agreement}}}\par",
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
