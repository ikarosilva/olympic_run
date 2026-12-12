# Frozen event data

This branch stores the analytics archive (`la2028/data/archive/`).
The daily workflow writes it. Nobody edits it by hand.

A counted event is frozen once, when it is final. Those files are never
changed or deleted. If VIS later disagrees, the new copy is added under
`la2028/data/archive/<tournament_no>/revisions/<date>/` and the original stays.
