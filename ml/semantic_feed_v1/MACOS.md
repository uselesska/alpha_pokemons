# macOS preparation and offline replay

Verified on macOS 26.6.2 / arm64, Python 3.13.0, Node 26.11.1,
npm 11.20.0, Git 2.50.1 and Codex CLI 0.163.0-alpha.11.2.
Python 3.13 matches `services/py-ai/pyproject.toml`. No Homebrew installation
or replacement of system tools was necessary.

From the repository root:

```sh
python3 -m venv ml/.scratch/macos-venv
ml/.scratch/macos-venv/bin/python -m pip install \
  -r ml/news_events_v1/requirements.txt \
  -r ml/company_profiles_v1/requirements.txt
PYTHONPATH=ml/company_profiles_v1 ml/.scratch/macos-venv/bin/python \
  -m pytest --import-mode=importlib ml -q
ml/.scratch/macos-venv/bin/ruff check ml/semantic_feed_v1 \
  ml/workflow_inspector_v1 ml/event_corpus_v1 ml/business_analysis_v1
ml/.scratch/macos-venv/bin/python -m ml.workflow_inspector_v1 --port 8873
```

Open http://127.0.0.1:8873. The Inspector is a local research tool, separate
from the team's frontend. Opening a page or composing a role feed makes no
inference requests. See [feed replay](reports/ml044/FEED_INSPECTOR.md).
Profile tests use the historical `from pipeline import ...` convention;
the explicit PYTHONPATH is necessary when running the entire monorepo's ML suite.

The restored Windows virtual environment is preserved but never executed.
Raw-response references containing backslashes are normalized only when read;
the saved corpus bytes remain unchanged. The existing OS locking code already
uses `fcntl.flock` on macOS. Tests exercise cross-process writer exclusion,
release after abrupt process exit, SQLite reservations, simultaneous trace
reading/atomic replacement, budget refusal and absence of automatic retries.
These checks use fake transports, not paid inference.

Company profile LF/CRLF differences are explained by the audit. Historical
byte fingerprints are retained. Bundled old recordings can be viewed, while
`Pipeline.current()` still refuses reuse against a mismatched dataset/version.
No fingerprint is silently rewritten to make a cache hit.

The base Python installation did not find its certificate authority bundle for
urllib. Dependency/skill installation used the installed trusted certifi bundle
via `SSL_CERT_FILE=$(python3 -m certifi)`. TLS verification was never disabled.

## Requested agent skills

Installed from the official `mattpocock/skills` repository using Codex's
skill-installer: grill-with-docs, improve-codebase-architecture, codebase-design,
tdd, diagnosing-bugs, code-review, handoff and setup-matt-pocock-skills.
The two grill-with-docs dependencies, grilling and domain-modeling, were also
installed. The SKILL.md files and relevant referenced procedures were readable
and used. Newly installed skills become discoverable by the host on the next turn;
this turn read the installed files directly. No issue labels, external issues,
GitHub workflows or root agent policy were created. Existing task documents
already supply the specification, review scope and ML-local artifact convention.

Official Ponytail 5.3.2 was installed as a Codex plugin after the user explicitly
approved its persistent hooks. `codex plugin list` reports enabled. Its activation
hook was executed with Node in an isolated ignored test state and emitted rules
successfully. Spec/Standards and complexity reviews use the actual installed
skills. This manual smoke does **not** prove the desktop host's persisted hook
trust or automatic lifecycle execution. The official installation requires
checking `/hooks` and starting a fresh thread; that UI trust state remains
unverified here. No hook-trust bypass flag was used.

Secrets stay in the existing local environment. Preparation checked only key
presence; the later explicitly authorized experiment checks the Gateway budget.
No key value is displayed or written into reports.

Whole-ML Ruff currently reports five pre-existing findings in
`company_profiles_v1/{contracts.py,pipeline.py,tests/test_pipeline.py,verify_results.py}`;
seven pre-existing files need formatting. They were left intact. Changed Python
files pass Ruff and format checks. The optional legacy PostgreSQL runtime test
requires TEST_DATABASE_URL; the default full-suite run records its skip explicitly.
