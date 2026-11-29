from ranker_diagnostics import classify_rank_reason


def test_location_and_work_authorization_are_hard_constraints():
    assert classify_rank_reason("explicit location/work-authorization restriction") == (
        "hard_constraint", "explicit location/work-authorization restriction"
    )


def test_excluded_titles_and_experience_are_profile_fit():
    assert classify_rank_reason("excluded job title") == ("profile_fit", "excluded job title")
    assert classify_rank_reason("experience above 3 years") == ("profile_fit", "experience above 3 years")


def test_unknown_reason_is_not_silently_misclassified():
    assert classify_rank_reason("new ranker rule") == ("needs_review", "new ranker rule")
