---
kind: changed
---
With REEF_SEARCH_PARTS enabled, recall now puts the matching part in `ref`
for partial passages of long engrams. `whole_ref` explicitly names the whole
engram; the duplicate `read_more` action is removed from these results.
The parts protocol is shorter and replaces the old whole-read instructions.
The switch remains off by default, with its existing responses unchanged.
