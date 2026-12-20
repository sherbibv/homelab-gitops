"""Prevent hard-coded home domains from returning to the repository.

Real domain values belong in Vault. Set ``HOME_DOMAIN`` in the environment to
enable this scan in CI or a local check; otherwise the test is skipped.
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOMAIN = os.environ.get("HOME_DOMAIN", "")
PATTERN = re.compile(re.escape(DOMAIN), re.IGNORECASE) if DOMAIN else None
SKIP_DIRS = {".git", "charts"}


def offenders():
    if PATTERN is None:
        return {}
    found = {}
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
        # skip vendored chart dependencies (charts/.../charts/), not the charts tree
        dirs[:] = [d for d in dirs if not (d == "charts" and os.path.abspath(base) != ROOT)]
        for name in files:
            if not name.endswith((".yaml", ".yml", ".md", ".py", ".sh", ".json")):
                continue
            path = os.path.join(base, name)
            rel = os.path.relpath(path, ROOT)
            if rel.split(os.sep)[0] == "charts" and "charts" in rel.split(os.sep)[1:-1]:
                continue
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            hits = len(PATTERN.findall(text))
            if hits:
                found[rel] = hits
    return found


@unittest.skipUnless(DOMAIN, "set HOME_DOMAIN to enable the domain scan")
class DomainLeakTest(unittest.TestCase):
    def test_no_new_file_names_the_domain(self):
        found = offenders()
        self.assertEqual(found, {}, "files naming the home domain: %s" % found)

    def test_docs_and_tests_are_clean(self):
        found = offenders()
        docs = {f: n for f, n in found.items()
                if f.startswith("docs/") or f == "README.md" or f.startswith("tests/")}
        self.assertEqual(docs, {}, f"documentation naming the home domain: {docs}")


if __name__ == "__main__":
    unittest.main()
