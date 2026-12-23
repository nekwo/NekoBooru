# What anchore/scan-action found, as tables for known-holes.yml.
def row: "| \(.artifact.name) \(.artifact.version) | \(.vulnerability.severity) | \(.vulnerability.fix.versions | join(", ")) | \(.vulnerability.id) |";
def rank: {Critical: 0, High: 1, Medium: 2, Low: 3}[.vulnerability.severity] // 4;
[.matches[] | select(.vulnerability.fix.state == "fixed")] as $fixed
| [.matches[] | select(.vulnerability.fix.state != "fixed")] as $open
| "\($fixed | length) with a fix, \($open | length) without one yet.",
  "", "| Package | Severity | Fixed in | Hole |", "|---|---|---|---|",
  ($fixed | sort_by(rank)[] | row),
  "", "Without a fix, serious only:", "", "| Package | Severity | Fixed in | Hole |", "|---|---|---|---|",
  ($open | sort_by(rank)[] | select(rank < 2) | row)
