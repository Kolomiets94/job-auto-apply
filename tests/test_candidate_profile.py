import candidate_profile


def test_reads_explicitly_labelled_contacts_from_resume_text(monkeypatch):
    monkeypatch.setenv(
        "RESUME_TEXT",
        "ФИО: Иван Иванов\nEmail: ivan@example.com\nТелефон: +7 900 123-45-67",
    )
    monkeypatch.delenv("REMOTE_JOB_NAME", raising=False)
    monkeypatch.delenv("REMOTE_JOB_EMAIL", raising=False)
    monkeypatch.delenv("REMOTE_JOB_PHONE", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)

    assert candidate_profile.load_candidate_profile() == {
        "name": "Иван Иванов",
        "email": "ivan@example.com",
        "phone": "+7 900 123-45-67",
    }


def test_explicit_environment_values_override_resume(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "Имя: Из резюме\nТелефон: +7 900 111-22-33")
    monkeypatch.setenv("REMOTE_JOB_NAME", "Проверенное Имя")
    monkeypatch.setenv("REMOTE_JOB_EMAIL", "candidate@example.com")
    monkeypatch.setenv("REMOTE_JOB_PHONE", "+7 900 444-55-66")

    assert candidate_profile.load_candidate_profile() == {
        "name": "Проверенное Имя",
        "email": "candidate@example.com",
        "phone": "+7 900 444-55-66",
    }


def test_invalid_email_and_phone_are_not_returned(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "Имя: Иван Иванов\nEmail: not-an-email\nТелефон: 123")
    monkeypatch.delenv("REMOTE_JOB_NAME", raising=False)
    monkeypatch.delenv("REMOTE_JOB_EMAIL", raising=False)
    monkeypatch.delenv("REMOTE_JOB_PHONE", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)

    assert candidate_profile.load_candidate_profile() == {"name": "Иван Иванов"}
