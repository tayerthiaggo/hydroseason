from pathlib import Path

import pytest

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore[no-redef]

from scripts.check_release_metadata import validate_release_metadata


def test_raster_extra_keeps_zarr_2_compatible_with_numcodecs():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert "numcodecs<0.16" in project["project"]["optional-dependencies"]["raster"]


def test_build_smokes_read_the_expected_version_from_project_metadata():
    workflow = Path(".github/workflows/test.yml").read_text(encoding="utf-8")

    expected_assertion = (
        "assert hydroseason.__version__ == "
        "'${{ steps.project-version.outputs.version }}'"
    )
    assert "id: project-version" in workflow
    assert workflow.count(expected_assertion) == 2
    assert "assert hydroseason.__version__ == '0.1.0'" not in workflow


def test_repository_metadata_is_consistent_before_release():
    assert validate_release_metadata(
        Path.cwd(), expected_tag=None, require_released=False
    ) == []


def test_release_mode_requires_version_heading_and_release_date(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="hydroseason"\nversion="0.1.0"\n', encoding="utf-8"
    )
    (tmp_path / "CITATION.cff").write_text(
        'version: "0.1.0"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    (tmp_path / "hydroseason").mkdir()
    (tmp_path / "hydroseason" / "__init__.py").write_text(
        '__version__ = "0.1.0"\n', encoding="utf-8"
    )
    errors = validate_release_metadata(
        tmp_path, expected_tag="v0.1.0", require_released=True
    )
    assert any("date-released" in error for error in errors)
    assert any("CHANGELOG" in error for error in errors)


def test_release_mode_rejects_mismatched_release_dates(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="hydroseason"\nversion="0.1.0"\n', encoding="utf-8"
    )
    (tmp_path / "CITATION.cff").write_text(
        'version: "0.1.0"\ndate-released: "2026-08-06"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n## [0.1.0] - 2026-08-10\n", encoding="utf-8"
    )
    (tmp_path / "hydroseason").mkdir()
    (tmp_path / "hydroseason" / "__init__.py").write_text(
        '__version__ = "0.1.0"\n', encoding="utf-8"
    )
    errors = validate_release_metadata(
        tmp_path, expected_tag="v0.1.0", require_released=True
    )
    assert "CITATION.cff date-released differs from CHANGELOG release date" in errors


def test_requires_python_matches_the_tested_interpreters():
    """An uncapped requires-python let pip install into Python 3.14, where
    the netCDF4/NumPy native ABI mismatch is a live crash risk and where CI
    has never run. The declared window and the CI matrices must agree."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    from pathlib import Path

    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    classifiers = pyproject["project"]["classifiers"]

    assert pyproject["project"]["requires-python"] == ">=3.10,<3.14"
    for minor in (10, 11, 12, 13):
        assert f"Programming Language :: Python :: 3.{minor}" in classifiers
    assert "Programming Language :: Python :: 3.14" not in classifiers

    workflow = Path(".github/workflows/test.yml").read_text(encoding="utf-8")
    assert workflow.count('python-version: ["3.10", "3.11", "3.12", "3.13"]') == 2


def test_no_gitignored_or_process_files_are_tracked_in_git():
    import shutil
    import subprocess

    if not shutil.which("git"):
        return
    res = subprocess.run(
        ["git", "ls-files", "-c", "-i", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        tracked_ignored = [f for f in res.stdout.splitlines() if f.strip()]
        assert tracked_ignored == [], f"Tracked files matching .gitignore: {tracked_ignored}"


def test_release_runtime_has_no_uncalibrated_bridge():
    source = Path("hydroseason/_regime.py").read_text(encoding="utf-8")

    assert "calibration defaults not installed" not in source


def test_docs_never_call_quality_grades_probabilities():
    import re

    banned = re.compile(
        r"probability of (?:being )?correct|confidence that .* is (?:true|correct)",
        re.I,
    )
    for path in list(Path("docs").rglob("*.md")) + [Path("README.md")]:
        assert not banned.search(
            path.read_text(encoding="utf-8")
        ), f"{path} describes a grade as a probability"


def test_docs_describe_seasonal_cv_skill_as_post_selection():
    text = Path("docs/trusting-dates.md").read_text(encoding="utf-8").lower()

    assert "post-selection" in text


def test_release_metadata_reports_the_version():
    import hydroseason

    assert hydroseason.__version__.startswith("0.3.1")


@pytest.mark.slow
def test_built_distributions_do_not_bundle_calibration_reports(tmp_path):
    import subprocess
    import sys
    import zipfile

    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(tmp_path)],
        check=True,
    )
    wheel = next(tmp_path.glob("*.whl"))

    with zipfile.ZipFile(wheel) as archive:
        wheel_names = set(archive.namelist())

    assert not any("calibration" in name for name in wheel_names)


def minimal_release_tree(tmp_path, *, version="0.2.0", policy=None):
    (tmp_path / "hydroseason").mkdir(parents=True, exist_ok=True)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname="hydroseason"\nversion="{version}"\n',
        encoding="utf-8",
    )
    (tmp_path / "hydroseason" / "__init__.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )
    (tmp_path / "hydroseason" / "_method_policy.py").write_text(
        f'    policy_id="hydroseason-v{policy or version}",\n', encoding="utf-8"
    )
    (tmp_path / "CITATION.cff").write_text(
        f'version: "{version}"\ndate-released: "2026-09-15"\n',
        encoding="utf-8",
    )
    return tmp_path


def test_release_mode_rejects_duplicate_version_headings(tmp_path):
    root = minimal_release_tree(tmp_path, version="0.2.0")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n## [0.2.0] - 2026-09-15\n## [0.2.0] - 2026-09-15\n",
        encoding="utf-8",
    )
    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert "CHANGELOG contains duplicate [0.2.0] headings" in errors


def test_publish_workflow_does_not_build_research_archive():
    workflow = Path(".github/workflows/publish.yml").read_text(encoding="utf-8")
    assert "case-studies.zip" not in workflow
    assert "zip -r" not in workflow


def test_release_metadata_enforces_clean_scope(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("git"):
        return

    root = minimal_release_tree(tmp_path, version="0.2.0")
    (root / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)

    forbidden_file = root / "docs" / "paper" / "draft.tex"
    forbidden_file.parent.mkdir(parents=True, exist_ok=True)
    forbidden_file.write_text("content", encoding="utf-8")
    subprocess.run(["git", "add", "docs/paper/draft.tex"], cwd=root, check=True, capture_output=True)

    errors = validate_release_metadata(root, require_released=False)
    assert any("Forbidden tracked files" in e and "docs/paper/draft.tex" in e for e in errors)


def test_release_metadata_enforces_scope_in_a_git_worktree(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("git"):
        return

    def git(*args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    main = tmp_path / "main"
    main.mkdir()
    git("init", cwd=main)
    git("config", "user.name", "Test User", cwd=main)
    git("config", "user.email", "test@example.com", cwd=main)
    (main / "README.md").write_text("x\n", encoding="utf-8")
    git("add", "README.md", cwd=main)
    git("commit", "-m", "init", cwd=main)
    worktree = tmp_path / "wt"
    git("worktree", "add", str(worktree), cwd=main)
    assert (worktree / ".git").is_file()

    root = minimal_release_tree(worktree, version="0.2.0")
    (root / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    forbidden_file = root / "docs" / "paper" / "draft.tex"
    forbidden_file.parent.mkdir(parents=True, exist_ok=True)
    forbidden_file.write_text("content", encoding="utf-8")
    git("add", "docs/paper/draft.tex", cwd=root)

    errors = validate_release_metadata(root, require_released=False)
    assert any("Forbidden tracked files" in e for e in errors)


def test_release_receipt_must_name_the_release_policy(tmp_path):
    import json

    root = minimal_release_tree(tmp_path, version="0.3.0")
    (root / "CHANGELOG.md").write_text("# Changelog\n## [0.3.0] - 2026-11-09\n", encoding="utf-8")
    docs = root / "docs"
    docs.mkdir()
    (docs / "method-policy-v0.3.0.json").write_text("{}", encoding="utf-8")
    (docs / "method-policy-v0.3.0-validation.json").write_text(
        json.dumps({"release_decision": "pass", "method_policy_id": "hydroseason-v0.2.0"}),
        encoding="utf-8",
    )
    errors = validate_release_metadata(root, expected_tag="v0.3.0", require_released=True)
    assert any("policy ID 'hydroseason-v0.2.0'" in e for e in errors)


def test_a_release_can_keep_the_method_of_an_earlier_one(tmp_path):
    import json

    root = minimal_release_tree(tmp_path, version="0.3.1", policy="0.3.0")
    (root / "CHANGELOG.md").write_text("# Changelog\n## [0.3.1] - 2026-09-15\n", encoding="utf-8")
    docs = root / "docs"
    docs.mkdir()
    errors = validate_release_metadata(root, expected_tag="v0.3.1", require_released=True)
    assert any("docs/method-policy-v0.3.0.json does not exist" in e for e in errors)

    (docs / "method-policy-v0.3.0.json").write_text("{}", encoding="utf-8")
    (docs / "method-policy-v0.3.0-validation.json").write_text(
        json.dumps({"release_decision": "pass", "method_policy_id": "hydroseason-v0.3.0"}),
        encoding="utf-8",
    )
    assert validate_release_metadata(root, expected_tag="v0.3.1", require_released=True) == []

    (root / "hydroseason" / "_method_policy.py").write_text("", encoding="utf-8")
    errors = validate_release_metadata(root, expected_tag="v0.3.1", require_released=True)
    assert any("names no method policy" in e for e in errors)


def test_release_metadata_enforces_tracked_gitignored_scope(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("git"):
        return

    root = minimal_release_tree(tmp_path, version="0.2.0")
    (root / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)

    (root / ".gitignore").write_text("*.secret\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore"], cwd=root, check=True, capture_output=True)

    secret_file = root / "test.secret"
    secret_file.write_text("shh", encoding="utf-8")
    subprocess.run(["git", "add", "-f", "test.secret"], cwd=root, check=True, capture_output=True)

    errors = validate_release_metadata(root, require_released=False)
    assert any("Tracked gitignored files" in e and "test.secret" in e for e in errors)


def test_release_metadata_validates_method_policy_and_receipt(tmp_path):
    import json

    root = minimal_release_tree(tmp_path, version="0.2.0")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n## [0.2.0] - 2026-09-15\n", encoding="utf-8"
    )

    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert any("Method policy manifest" in e for e in errors)
    assert any("Method validation receipt" in e for e in errors)

    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "method-policy-v0.2.0.json").write_text('{"policy_id": "hydroseason-v0.2.0"}', encoding="utf-8")

    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert not any("Method policy manifest" in e for e in errors)
    assert any("Method validation receipt" in e for e in errors)

    receipt_data = {
        "release_decision": "fail",
        "method_policy_id": "hydroseason-v0.2.0",
        "validation_environment": {"python_version": "3.12.0"},
    }
    receipt_file = docs / "method-policy-v0.2.0-validation.json"
    receipt_file.write_text(json.dumps(receipt_data), encoding="utf-8")
    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert any("release_decision must be 'pass'" in e for e in errors)

    receipt_data["release_decision"] = "pass"
    receipt_data["method_policy_id"] = "wrong-policy"
    receipt_file.write_text(json.dumps(receipt_data), encoding="utf-8")
    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert any("policy ID" in e and "wrong-policy" in e for e in errors)

    receipt_data["method_policy_id"] = "hydroseason-v0.2.0"
    receipt_data["validation_environment"] = {"python_version": "3.14.1"}
    receipt_file.write_text(json.dumps(receipt_data), encoding="utf-8")
    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert any("Python version" in e and ">=3.10,<3.14" in e for e in errors)

    receipt_data["validation_environment"] = {"python_version": "3.12.3"}
    receipt_file.write_text(json.dumps(receipt_data), encoding="utf-8")
    errors = validate_release_metadata(root, expected_tag="v0.2.0", require_released=True)
    assert errors == []


