"""Agronomist review of the advisor's knowledge base.

  python scripts/kb_review.py status
  python scripts/kb_review.py packet --out ../docs/KB_REVIEW_PACKET.md      # a sheet to print or email
  python scripts/kb_review.py approve water_awd soil --by "Dr A. Rahman, agronomist, BRRI" \
         --verified-source "Bangladesh Rice Research Institute (BRRI) Factsheet: Water Management"
  python scripts/kb_review.py revoke soil

`approve` records WHO signed off and a fingerprint of the exact wording they saw. If the advice is edited
afterwards the sign-off lapses on its own (the app then shows the entry as not reviewed), so a review can
never vouch for text the reviewer did not read. Edits to search keywords or follow-up questions do not
count as changing the advice. The app shows reviewer names to farmers, so use real names, with consent.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.advisory_retrieval import KB_PATH  # noqa: E402
from app.services.advisory_service import content_fingerprint, is_reviewed  # noqa: E402


def load() -> Dict:
    return json.loads(KB_PATH.read_bytes().decode("utf-8"))


def save(kb: Dict) -> None:
    # Same shape as the file on disk (one-space indent, no trailing newline, and whichever line ending
    # the file already uses), so a sign-off changes only the lines it touches.
    crlf = b"\r\n" in KB_PATH.read_bytes()
    text = json.dumps(kb, indent=1, ensure_ascii=False)
    if crlf:
        text = text.replace("\n", "\r\n")
    KB_PATH.write_bytes(text.encode("utf-8"))


def find(kb: Dict, entry_id: str) -> Dict:
    for entry in kb["entries"]:
        if entry["id"] == entry_id:
            return entry
    raise SystemExit(f"No entry with id '{entry_id}'. Known ids: {', '.join(e['id'] for e in kb['entries'])}")


def status_line(entry: Dict) -> str:
    if is_reviewed(entry):
        return f"reviewed by {entry['reviewed_by']} on {entry.get('reviewed_on', '?')}"
    if entry.get("reviewed"):
        return "SIGN-OFF LAPSED (the advice changed after review, or no name/fingerprint is recorded)"
    return "not reviewed"


def cmd_status(_args) -> int:
    kb = load()
    entries = kb["entries"]
    done = sum(is_reviewed(e) for e in entries)
    print(f"{done} of {len(entries)} entries reviewed.\n")
    for e in entries:
        print(f"  {e['id']:<22} {status_line(e)}")
    return 0


def cmd_packet(args) -> int:
    kb = load()
    wanted = set(args.only or [])
    entries = [e for e in kb["entries"] if (not wanted or e["id"] in wanted) and not (args.unreviewed and is_reviewed(e))]
    lines = [
        "# Knowledge base review packet",
        "",
        "Thank you for reviewing this. Each entry below is advice that Ankur may show a farmer in English and in Bangla. "
        "For each one please check that the advice is **correct and safe for smallholder farmers in Bangladesh**, that the "
        "**Bangla says the same thing as the English**, and whether each listed **source** really says what the entry "
        "claims. Tick a decision and write corrections in the space given.",
        "",
        "Nothing here has been reviewed yet unless it says so. Entries are listed by their id.",
        "",
    ]
    for e in entries:
        lines += [
            "---",
            "",
            f"## {e['id']}: {e['title']['en']}",
            "",
            f"*Crops:* {', '.join(e.get('crops', [])) or 'any'}  |  *Status:* {status_line(e)}",
            "",
            "**English**",
            "",
            e["body"]["en"],
            "",
            *[f"- {b}" for b in e["bullets"]["en"]],
            "",
            f"*Caution shown:* {e['caution']['en']}",
            "",
            "**বাংলা**",
            "",
            e["body"]["bn"],
            "",
            *[f"- {b}" for b in e["bullets"]["bn"]],
            "",
            f"*সতর্কতা:* {e['caution']['bn']}",
            "",
            "**Sources the entry cites** (tick only the ones you checked and that support the advice):",
            "",
            *([f"- [ ] {s}" for s in e.get("sources", [])] or ["- (none listed)"]),
            "",
            "**Decision**",
            "",
            "- [ ] Correct as written",
            "- [ ] Correct with the changes below",
            "- [ ] Not safe or not correct: remove it",
            "",
            "Changes (English / Bangla):",
            "",
            "&nbsp;",
            "",
            "&nbsp;",
            "",
            f"Reviewer name, role, organisation: ______________________   Date: ____________   (entry fingerprint {content_fingerprint(e)})",
            "",
        ]
    text = "\n".join(lines)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"Wrote {len(entries)} entries to {args.out}")
    else:
        print(text)
    return 0


def cmd_approve(args) -> int:
    if not args.by.strip():
        raise SystemExit("--by must name the reviewer (name, role, organisation).")
    kb = load()
    on = args.on or date.today().isoformat()
    for entry_id in args.ids:
        entry = find(kb, entry_id)
        for source in args.verified_source or []:
            if source.strip() not in [s.strip() for s in entry.get("sources", [])]:
                raise SystemExit(f"'{source}' is not one of {entry_id}'s sources; add or correct it in the file first.")
        entry["reviewed"] = True
        entry["reviewed_by"] = args.by.strip()
        entry["reviewed_on"] = on
        entry["reviewed_hash"] = content_fingerprint(entry)
        if args.verified_source:
            merged: List[str] = list(entry.get("verified_sources", []))
            merged += [s.strip() for s in args.verified_source if s.strip() not in merged]
            entry["verified_sources"] = merged
        print(f"approved {entry_id}")
    save(kb)
    return 0


def cmd_revoke(args) -> int:
    kb = load()
    for entry_id in args.ids:
        entry = find(kb, entry_id)
        entry["reviewed"] = False
        for key in ("reviewed_by", "reviewed_on", "reviewed_hash"):
            entry.pop(key, None)
        print(f"revoked {entry_id}")
    save(kb)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show review status of every entry").set_defaults(run=cmd_status)

    packet = sub.add_parser("packet", help="write a printable review sheet")
    packet.add_argument("--out", type=Path)
    packet.add_argument("--only", nargs="*", help="entry ids to include (default: all)")
    packet.add_argument("--unreviewed", action="store_true", help="skip entries that are already reviewed")
    packet.set_defaults(run=cmd_packet)

    approve = sub.add_parser("approve", help="record a reviewer's sign-off on the current wording")
    approve.add_argument("ids", nargs="+")
    approve.add_argument("--by", required=True, help='reviewer, e.g. "Dr A. Rahman, agronomist, BRRI"')
    approve.add_argument("--on", help="date reviewed, YYYY-MM-DD (default: today)")
    approve.add_argument("--verified-source", action="append", help="a listed source the reviewer checked (repeatable)")
    approve.set_defaults(run=cmd_approve)

    revoke = sub.add_parser("revoke", help="remove a sign-off")
    revoke.add_argument("ids", nargs="+")
    revoke.set_defaults(run=cmd_revoke)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
