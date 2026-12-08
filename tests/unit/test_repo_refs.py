import pytest

from backend.core.errors import ValidationFailed
from backend.core.safety import normalize_repo_ref
from frontend.components.repo_onboarding import find_repo_in_text


@pytest.mark.parametrize(
    "ref",
    [
        "spring-projects/spring-petclinic",
        "https://github.com/spring-projects/spring-petclinic",
        "https://github.com/spring-projects/spring-petclinic.git",
        "github.com/spring-projects/spring-petclinic/tree/main/src",
        "  https://www.github.com/spring-projects/spring-petclinic/  ",
    ],
)
def test_normalize_accepts_github_forms(ref):
    assert normalize_repo_ref(ref) == "spring-projects/spring-petclinic"


@pytest.mark.parametrize(
    "ref",
    [
        "https://evil.com/a/b",
        "https://github.com.evil.com/a/b",
        "https://user@github.com/a/b",
        "http://169.254.169.254/a/b",
        "a",
        "../x/y",
        "https://github.com/a",
    ],
)
def test_normalize_rejects_other_hosts_and_garbage(ref):
    with pytest.raises(ValidationFailed):
        normalize_repo_ref(ref)


def test_find_repo_in_chat_message():
    assert find_repo_in_text("explain https://github.com/pallets/itsdangerous.git please") == "pallets/itsdangerous"
    assert find_repo_in_text("see github.com/a-b/c_d/issues/3") == "a-b/c_d"
    assert find_repo_in_text("no repo here") == ""
