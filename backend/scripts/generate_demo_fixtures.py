"""Generate three valid synthetic vocational certificate PDF fixtures for DEV-05.

All generated PDFs are clearly marked:
    SYNTHETIC DEMO - NOT A REAL CERTIFICATE
"""

from __future__ import annotations

from pathlib import Path


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_simple_pdf(lines: list[str]) -> bytes:
    """Build a minimal, standards-compliant 1-page machine-readable PDF."""
    content_ops = ["BT", "/F1 12 Tf", "50 760 Td", "18 TL"]
    for idx, line in enumerate(lines):
        escaped = _escape_pdf_text(line)
        if idx == 0:
            content_ops.append(f"({escaped}) Tj")
        else:
            content_ops.append(f"T* ({escaped}) Tj")
    content_ops.append("ET")
    stream_bytes = "\n".join(content_ops).encode("utf-8")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        (
            f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)


def main() -> None:
    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    docs = {
        "demo_iti_electrician_match.pdf": [
            "SYNTHETIC DEMO - NOT A REAL CERTIFICATE",
            "VoxFuture Vocational Training Certificate (Fictional Fixture 1)",
            "Candidate Name: Priya Sharma",
            "Qualification: ITI",
            "Trade: Electrician",
            "Completion Year: 2024",
            "Issuing Institution: Demo Government ITI Pune",
            "Certificate Reference: DEMO-ITI-2024-001",
        ],
        "demo_iti_electrician_year_conflict.pdf": [
            "SYNTHETIC DEMO - NOT A REAL CERTIFICATE",
            "VoxFuture Vocational Training Certificate (Fictional Fixture 2 - Conflict)",
            "Candidate Name: Priya Sharma",
            "Qualification: ITI",
            "Trade: Electrician",
            "Completion Year: 2025",
            "Issuing Institution: Demo Government ITI Pune",
            "Certificate Reference: DEMO-ITI-2025-002",
        ],
        "demo_incomplete_missing_qualification.pdf": [
            "SYNTHETIC DEMO - NOT A REAL CERTIFICATE",
            "VoxFuture Vocational Training Certificate (Fictional Fixture 3 - Incomplete)",
            "Candidate Name: Priya Sharma",
            "Trade: Electrician",
            "Issuing Institution: Demo Government ITI Pune",
            "Certificate Reference: DEMO-INC-003",
        ],
    }

    for filename, lines in docs.items():
        path = fixtures_dir / filename
        path.write_bytes(build_simple_pdf(lines))
        print(f"Generated {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
