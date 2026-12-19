---
name: recall
description: Answer from Reef memory, using the passages that fit the question
argument-hint: <topic or question>
---

Answer this from Reef: $ARGUMENTS

1. On the first call, use `load_index(question=...)` and answer from
   its `recall` passages. If the index is already loaded, use `recall`
   directly. Use the person's words and give a short reason.
2. For related questions, pass `questions=[...]` instead on either tool.
   Ask up to five at once. The result limit is shared. Each passage
   lists which questions it matched, starting at zero.
3. Call `open` on a ref only if its passage is not enough. A passage from
   inside a stored file names its page, and its ref ends in `#page=N`: open
   that ref to read the file from that page on.
4. Answer from what you read, and name the space and engram behind each claim,
   or the file and its page.

If Reef holds nothing on this, say so plainly. Do not fill the gap with your
own guesses. An invented memory is worse than an absent one.
