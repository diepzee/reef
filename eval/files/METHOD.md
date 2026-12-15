# First file-library measurement

Frozen on 15 December 2026, before the first measurement. This method has no
score target. Keep the questions, bytes and settings fixed after the run starts.
Report failures; do not rewrite questions or files to improve the score.

1. Use only `reef_file_library_166` on localhost port 5433, as the ordinary
   `reef` application role. Set `DATABASE_URL` before importing Reef. Apply
   the application's migrations. Never open the development database.
2. Create a fresh person and one space named `library`. Do not create the
   usual starter engrams. This memory must contain only library files.
3. Use all 17 manifest entries, in manifest order, with two questions each.
   Build the two generated PDF files on demand. Check every size and SHA-256
   before storing any file. File descriptions contain only the fixture id.
   Facts, questions and answers stay out of descriptions and engrams.
4. Call the product's `store_file` method. Replace only its S3 object adapter
   with local disk storage. Keep validation, row security, metadata and
   reading requests unchanged. Call `filetext.read_file`, as the worker does,
   in separate transactions until that file reaches a final state. Do not
   drain the general job queue. Record each file's state, error, reported page
   count, stored page count, nonempty page count and reader counts.
5. Keep all product limits at their defaults: 25,000,000 bytes per upload,
   200 pages per file and 20,000 characters per text page. The 24,999,999-byte
   PDF should be accepted; the 25,000,001-byte PDF should be refused. The
   201-page PDF should retain only its first 200 pages. These are boundary
   checks, not predictions of retrieval quality. The 10 MB repository limit
   excludes generated files, as agreed with the owner.
6. Enable local file reading. Use Tesseract with the default `nld+fra+eng`
   languages and 200 dpi, and Reef's local parsers for the other formats.
   Use `embeddinggemma:300m` served by Ollama on localhost port 11434. Embed
   every stored file through `embedding.embed_file`. Verify that none lacks
   its required vectors. Do not call an outside model, reranker or dream.
7. Ask every manifest question once through product `recall`, with
   `space="library"` and `limit=5`, in manifest order. Keep the default search
   settings, including the default file quota. Save all returned passages.
   No chat model generates or judges answers. If embedding infrastructure
   fails while populating vectors, stop and retain the incomplete run.
8. The primary result is a nonempty passage from the correct file in the
   first five results: matching file reference, `kind="file"`, and a non-null
   page number. A metadata-only hit does not count. A secondary, stricter
   result checks whether that passage contains the manifest answer, ignoring
   case and repeated whitespace. It is a literal coverage check, not a
   semantic answer judge. Record both; a right-file hit can lack the answer.
9. Include unsupported files and the refused upload in the full denominator
   of 34 questions. Also report the denominator for accepted, readable files
   separately. Report per kind: selected files, stored files, fully and partly
   read files, stored pages, question count, right-file hits and answer
   coverage. List every miss and every unexpected reading outcome.
10. Save the method, manifest, generator and runner hashes, source commit,
    settings, package versions and start time before loading. Keep run output
    in a new directory. Do not overwrite or delete earlier evidence.

This is a small, deliberately varied fictional library. It does not estimate
accuracy on real documents, files mixed with engrams, or resistance to prompt
injection. The injection case checks that hostile wording can be stored and
retrieved as document text; no assistant is asked to follow it.
