Aliases: data indexing lessons, concept-map lessons, index branch, by-hand lessons, imgui_md markdown
Map:
- data-indexing-concept-map/
  - Sorted concept ID index -> terms.txt
  - Completed `index` subtree cards (13) -> concepts/ :: index.json, index-entry.json, record-locator.json, file-id.json, key.json, offset.json, record.json, file.json, string.json, equality.json, integer.json, arithmetic.json, byte.json
- app/
  - Lesson Markdown renderer & wikilink rewriter -> lesson_reader.py :: WIKILINK_PATTERN, preprocess_lesson_markdown, render_lesson_reader

Active:
- Each lesson card must teach the concept thoroughly enough to explain it simply and work/replicate it by hand (concrete worked trace, by-hand exercises, and verification checks).
- Follow 15-key `/concept-map` JSON schema with `status: "generated"`, `foundational: true` iff `prerequisites` is `[]`, and `terms.txt` synced 1:1 with `concepts/*.json`.
- Keep lesson Markdown compatible with `imgui_md` (observed: no Mermaid/MathJax rendering, card header already uses `## {card.title}`): start sections at `###`, use ASCII fenced diagrams and plain-text formulas, and keep `[[concept-id]]` / `[[concept-id|label]]` wikilinks outside code fences.
- Share one consistent bookstore catalog example (`books_01.dat` / `books_02.dat`, codes `BK-104`, `BK-207`, `BK-319`, `BK-412`, `BK-508`) across the `index` branch for cohesive cross-card navigation.
