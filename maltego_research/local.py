"""Classic Local Transforms. Keep stdout a single XML response, including failures."""
import sys

from .codex import run_case
from .model import Invalid, case_key
from .output import local_review, xml
from .store import database


def transform(args):
    # The wizard supplies the verb and DB path before the untrusted entity value.
    # No option parsing, interpolation, graph-supplied filenames, or shell calls.
    if len(args) >= 3 and args[0] == "read":
        with database(args[1], readonly=True) as db:
            return local_review(*db.approved(case_key(args[2])))
    if len(args) >= 4 and args[0] == "propose":
        allowed, selected = case_key(args[2]), case_key(args[3])
        if allowed != selected:
            raise Invalid("The selected case is outside this Transform's configured scope.")
        with database(args[1]) as db:
            token = run_case(db, selected)
        return xml(f"Proposal {token[:12]} staged. Inspect and decide in the CLI.")
    raise Invalid("Check the fixed command, database and case value in the Transform settings.")


def main():
    try:
        payload = transform(sys.argv[1:])
    except Invalid as exc:
        payload = xml(str(exc))
    except Exception:
        payload = xml("Transform failed. Check the database, Codex installation and case with the CLI.")
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
