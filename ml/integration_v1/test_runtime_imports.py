"""Package imports must work without adding experiment folders to sys.path."""

import subprocess
import sys


def test_profile_context_package_import():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from ml.company_profiles_v1.integration import llm_context; assert callable(llm_context)",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
