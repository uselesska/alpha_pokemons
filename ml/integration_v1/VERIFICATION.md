# NE-08 specification and delivery checks

Дата: 2026-10-23. Initial HEAD 19bfa76, branch codex/ml-news-events-v1.
NE-07 module already existed as untracked user-authorized work; preserve it.
NE-08 adds only ml/integration_v1. Backend, Front, contracts, source news,
company profiles and original NE04–07 results remain unchanged.

## Spec / ticket NE-08

Deliver existing ML results to the team without another ML research cycle:
exact contract mapping, reproducible candidate package, schema assessment,
fastest honest UI path, executable Back-1/Back-2 handoff, offline verification.
Public seams under test are the export and integration contract checks explicitly
requested by the task. No HTTP endpoint, DB worker or new model belongs in ML.
The user explicitly authorizes autonomous completion of this integration preparation;
the older News→Events implementation gate does not require another approval here.

Decisions: maintain candidate type; do not assign impact/confidence by convention;
do not remap real ML companies to synthetic fixture IDs. A direct fixture import
and B production pipeline are both blocked under unchanged contracts. Chosen
fastest honest implementation by team: small separate candidate preview with fixture
input, using the new package; proposed API explicitly distinguished from current API.

TDD: initial export test failed ModuleNotFoundError before implementation. Positive
package test then passed. Expanded tests cover 12 exact candidates, both origins,
schema rejection/missing impact, source hash manifest, tampering with company/score/
status/hypothesis/features/sources/provenance, duplicate rejection, all eight real
Insight fixtures and nonintersection of all 115 ML company IDs with fixture IDs.
Tests use checked-in examples, not previous developer scratch files.

The contract model imported from read-only services/py-ai/src generates the exact
committed Insight JSON Schema (serialization mode). No validator is bypassed and no
new dependency added. All 12 candidates fail genuine Insight validation as expected;
this is a successful compatibility diagnostic, not a successful Insight adaptation.
No claim of direct execution by Go fixture loader or HTTP/DB end-to-end is made.

## Review and verification ledger

Initial implementer Ponytail review: reuse rank, read_events, baseline and existing
Insight model. No separate candidate scoring/model/HTTP implementation. Preserve
cards by exact equality. Export limited intentionally to current snapshot without
Go cluster map; documented as local delivery verifier, not production importer.

Separate Spec and Standards reviews requested on NE-08 worktree files (new untracked
files are read directly; a HEAD diff alone would omit them). Findings and final test
counts are appended after reviews and verification. Generated outputs stay in
ml/.scratch/ne08; checked-in examples are integration-test inputs with provenance.

Final checks: 97 tests PASS (56 NewsEvent, 4 matcher, 10 new integration checks,
27 existing Python Insight contract checks); Ruff check and format PASS.
Artifact: ml/.scratch/ne08/integration-package/package.json and candidates.jsonl.
12 cards exactly reproduced on 727 news / 115 profiles; 3 saved Gemma and 9 baseline;
0 publishable Insights. Existing eight fixture Insights passed model validation.
No files under services/contracts/data/.github differ from HEAD. Initial source
SHA256 news 00145a651e81100c52ef819d87f325bcb4f49ba7eb06c62d0c8145f1aece0c8f
and profiles 486072c16e74caeace0dc304f953cec30e099d61a30faa584770a0374107a792
match NE-06 discovery hashes; actual full digests are in package manifest.

Independent Standards review: no blocking findings, one evidence mismatch noted
(test checked example IDs while docs claimed all profiles). Independent Spec review:
same test mismatch and insufficiently exact profile field map. Both resolved:
test now loads all 115 IDs; COMPATIBILITY includes explicit source/destination paths,
allowed conversions and blocked monetary fields. Implementer Ponytail review:
reuse existing components, preserve exact candidates, no service/config duplication.
Reviewers performed static review; test execution was by implementer.

Not checked: actual Go loader/HTTP/DB/Front E2E (not implemented in this task), network
availability of real URLs, semantic quality of Gemma/baseline. These remain separate
from validated source consistency and honest schema incompatibility diagnostics.
