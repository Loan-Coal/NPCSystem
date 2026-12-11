"""
Module: certification
Layer: tooling (llm_lab)
Purpose: Certify a judge per question against the human labels, by a fixed rule.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.golden_labels import GoldenLabel
from llm_lab.judge import Verdict
from llm_lab.judge_report import pair_kappa
from llm_lab.label_batch import QUESTIONS
from llm_lab.verdict_store import read_verdicts

MIN_LABELLED = 40
MIN_FAILING = 8
MIN_KAPPA = 0.60
CERTIFICATE_FILE = Path(__file__).parent / "runs" / "certification.json"


class JudgeNotCertified(Exception):
    """The certificate is missing or stale."""


class QuestionResult(BaseModel):
    """One question's agreement with the human labels."""

    model_config = ConfigDict(frozen=True)

    labelled: int
    failing: int
    kappa: float | None
    kappa_low: float | None
    kappa_high: float | None
    certified: bool


class Certificate(BaseModel):
    """The written certificate."""

    model_config = ConfigDict(frozen=True)

    model: str
    digest: str
    questions_sha256: str
    label_count: int
    whole_reply_kappa: float | None
    questions: dict[str, QuestionResult]
    code_only: tuple[str, ...]
    certified: bool


def questions_sha(path: Path) -> str:
    """Return the sha256 of the questions file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def certify(
    verdicts: Sequence[Verdict], labels: Sequence[GoldenLabel], *, questions: Sequence[str],
    code_only: Sequence[str], model: str, digest: str, questions_sha256: str,
) -> Certificate:
    """Apply the certification rule; verdict keys are "<reply key>:<question>"."""
    clear = {label.key: label for label in labels if label.verdict in ("pass", "fail")}
    judged = {v.key: v.passed for v in verdicts if v.passed is not None}
    results: dict[str, QuestionResult] = {}
    for question in (q for q in questions if q not in code_only):
        rows = [(key, judged[f"{key}:{question}"], question not in label.failed)
                for key, label in clear.items() if f"{key}:{question}" in judged]
        failing = sum(not truth for _, _, truth in rows)
        kappa, low, high = pair_kappa(rows)
        results[question] = QuestionResult(
            labelled=len(rows), failing=failing, kappa=kappa, kappa_low=low, kappa_high=high,
            certified=len(rows) >= MIN_LABELLED and failing >= MIN_FAILING and kappa is not None
            and kappa >= MIN_KAPPA,
        )
    asked = [q for q in questions if q not in code_only]
    whole = [
        (key, all(judged[f"{key}:{q}"] for q in asked), label.verdict == "pass")
        for key, label in clear.items() if all(f"{key}:{q}" in judged for q in asked)
    ]
    whole_kappa = pair_kappa(whole)[0]
    return Certificate(
        model=model, digest=digest, questions_sha256=questions_sha256, label_count=len(whole),
        whole_reply_kappa=whole_kappa, questions=results, code_only=tuple(code_only),
        certified=whole_kappa is not None and whole_kappa >= MIN_KAPPA and all(r.certified for r in results.values()),
    )


def write_certificate(certificate: Certificate, path: Path = CERTIFICATE_FILE) -> None:
    """Write the certificate as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(certificate.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")


def certified_judge(
    *, digest: str, questions_path: Path, path: Path = CERTIFICATE_FILE,
) -> Certificate:
    """Return the certificate, or raise JudgeNotCertified when missing, stale or not certified."""
    if not path.exists():
        raise JudgeNotCertified(f"no certificate at {path}; run `python -m llm_lab certify MODEL`")
    certificate = Certificate.model_validate_json(path.read_text(encoding="utf-8"))
    if certificate.questions_sha256 != questions_sha(questions_path) or certificate.digest != digest:
        raise JudgeNotCertified("the certificate is stale: the questions file or the model changed")
    if not certificate.certified:
        raise JudgeNotCertified(f"{certificate.model} is not certified")
    return certificate


def certify_command(model: str, labels: Sequence[GoldenLabel], verdict_file: Path) -> int:
    """Certify a judge from its stored verdicts and write the certificate; exit 0 only when certified."""
    verdicts = [v for v in read_verdicts(verdict_file) if v.judge == model and v.view == "facts" and ":" in v.key]
    if not verdicts or not labels:
        sys.stderr.write(f"nothing to certify: need verdicts of {model} (`judge {model} --questions`) and labels\n")
        return 1
    digest = verdicts[-1].digest
    spec = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    code_only = [name for name, question in spec.items() if question.get("code_only")]
    certificate = certify(
        [v for v in verdicts if v.digest == digest], labels, questions=list(spec), code_only=code_only,
        model=model, digest=digest, questions_sha256=questions_sha(QUESTIONS),
    )
    write_certificate(certificate)
    for name, result in certificate.questions.items():
        sys.stdout.write(f"{name:14} n={result.labelled} failing={result.failing} kappa={result.kappa} "
                         f"{'certified' if result.certified else 'NOT certified'}\n")
    sys.stdout.write(f"whole reply kappa={certificate.whole_reply_kappa}; "
                     f"{'CERTIFIED' if certificate.certified else 'NOT certified'}\n")
    return 0 if certificate.certified else 1
