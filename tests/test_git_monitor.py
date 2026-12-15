import git_monitor as gm


def test_command_classification():
    assert gm.is_pr_create("gh pr create --title x")
    assert not gm.is_pr_create("gh pr view")
    assert gm.is_commit_like('git commit -m "x"') and gm.is_commit_like("git add .")
    assert not gm.is_commit_like("git status")


def test_parse_pr_url():
    assert gm.parse_pr_url("Created https://github.com/a/b/pull/12\n") == "https://github.com/a/b/pull/12"
    assert gm.parse_pr_url("error") is None


def test_diff_added_text():
    d = "+++ b/f\n+secret\n-old\n context\n+x"
    assert gm.diff_added_text(d) == "secret\nx"


def test_missing_gh(monkeypatch):
    monkeypatch.setattr(gm.shutil, "which", lambda n: None if n == "gh" else "/usr/bin/" + n)
    assert gm.pr_exists_for_branch(None) is None
    assert gm.completed_review_count("https://github.com/a/b/pull/1") is None


def test_missing_git(monkeypatch, tmp_path):
    monkeypatch.setattr(gm.shutil, "which", lambda n: None)
    assert gm.head_sha(str(tmp_path)) is None and gm.staged_diff(str(tmp_path)) == ""
    assert gm.is_repo(str(tmp_path)) is False and gm.diff_stats(str(tmp_path)) == (0, 0)


def test_not_a_repo(tmp_path):
    assert gm.head_sha(str(tmp_path)) is None
    assert gm.is_repo(str(tmp_path)) is False


def test_completed_review_count(monkeypatch):
    monkeypatch.setattr(gm, "gh_available", lambda: True)
    monkeypatch.setattr(gm, "_run", lambda *a, **k: '{"reviews":[{"state":"APPROVED"},{"state":"PENDING"},{"state":"COMMENTED"}]}')
    assert gm.completed_review_count("u") == 2
    monkeypatch.setattr(gm, "_run", lambda *a, **k: "garbage")
    assert gm.completed_review_count("u") is None


def test_pr_exists(monkeypatch):
    monkeypatch.setattr(gm, "gh_available", lambda: True)
    monkeypatch.setattr(gm, "_run", lambda *a, **k: '{"number": 3}')
    assert gm.pr_exists_for_branch(None) is True
    monkeypatch.setattr(gm, "_run", lambda *a, **k: None)
    assert gm.pr_exists_for_branch(None) is None
