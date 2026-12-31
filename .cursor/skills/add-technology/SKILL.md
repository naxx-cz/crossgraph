---
name: add-technology
description: Add CrossGraph support for one language, framework, or boundary kind, with extractor, fixtures, tests, and docs.
---

# Add support for a new technology

One technology per pull request. Do not mix unrelated extractors.

## Steps

1. Read [docs/configuration.md](../../../docs/configuration.md) and `src/crossgraph/extract/pipeline.py` so the new extractor plugs into the existing scan path.
2. Add or extend an extractor under `src/crossgraph/extract/`. Reuse `FileContext`, `Extraction`, and existing node/edge kinds when they already model the boundary.
3. Wire the extractor in `extract_file()` and, if needed, `is_indexable_file()`. Dispatch by language the same way `extract_backends` and `extract_web` do.
4. If the new nodes must join across repositories, add or extend a linker in `src/crossgraph/linker.py`.
5. Add fixtures under `tests/fixtures/`. Include a focused file fixture and a multi-repo fixture when the feature is cross-repo.
6. Add unit tests and, when linking matters, a multi-repo test. Follow nearby tests such as `tests/test_backends.py` and `tests/test_backends_multi_repo.py`.
7. Update [docs/configuration.md](../../../docs/configuration.md) supported stacks. Update README only when the user-facing capability list changes.
8. Run `bash scripts/check-all.sh`.
9. Open a pull request titled `feat: add <technology> extractor` (or the matching Conventional Commit).

## Do not

- Add a second unrelated technology in the same pull request.
- Change MCP payload shapes unless the task requires it. If you must, use `feat!:` or a `BREAKING CHANGE:` footer.
