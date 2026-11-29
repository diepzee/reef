VERDICT: revise
FINDINGS: 2
BLOCKING: 2
SENT BACK: X-a, X-b

1. [blocking] **X-a · A11** · `personal/file/peilnet-2-2-changelog.txt`. Issue 402 now promises that no readings are missed after reconnection. ADR-004 says the gateway drops the oldest readings when its 72-hour buffer fills. Say that the gateway resends the readings still in its buffer.
2. [blocking] **X-b · A5** · `personal/file/copenhagen-2026-02-itinerary.txt`. Both flight entries use “Brussels Airport,” the recognisable brand of the real airport operator. Use a geographic description such as “the airport at Zaventem” in both entries and align the roster, `travel-700`, `travel-701`, and their manifest anchors.