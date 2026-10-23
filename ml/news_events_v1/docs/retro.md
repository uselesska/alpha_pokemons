# Retrospective

Worked: isolated ML subtree, user-approved interface, actual red→green checks, deterministic evidence and fake transport, frozen author labels, independent read-only review. No profile data or source snapshot changed; no real model budget consumed.

Review caught boundary bugs that happy-path tests missed: long titles, malformed usage metadata, Russian calendar dates, numeric substring matches, gateway cache identity, false gas tags, alternative-label macro-F1 and forged evaluation tags. Added regression assertions and fixed shared logic. Windows shell piping initially replaced Cyrillic in generated synthetic fixtures with question marks; replaced it with a checked-in UTF-8 generator and reran the fixtures/tests.

Deliberately deferred: distributed worker/budget, embedding dedup, company personalization, broad gazetteer, Qwen experiment and live quality claims. Next useful evidence is a bounded gateway capability smoke test, then a separately budgeted frozen-control evaluation and real backend integration. Do not improve the prompt by reading control-label mistakes into it.
