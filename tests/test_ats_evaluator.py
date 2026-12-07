from ats_evaluator import build_market_report, review_lead


RESUME = (
    "Junior Frontend Developer. React, TypeScript, JavaScript, Redux Toolkit, "
    "REST API, HTML, CSS. Personal project work since August 2024 with CRUD, "
    "authentication, protected routes and validation. English B1."
)


def test_review_lead_exposes_structured_gap_flags():
    lead = {
        "title": "Junior React Frontend Developer",
        "description": "React, TypeScript, Node.js. Commercial experience required.",
        "experience": "От 1 года",
        "key_skills": ["React", "TypeScript", "Node.js"],
    }

    reviewed = review_lead(lead, RESUME)

    assert reviewed["ats_method"] == "transparent_heuristic_v1"
    assert "node.js" in reviewed["ats_missing_keywords"]
    assert reviewed["ats_experience_gap"] is True
    assert reviewed["ats_commercial_gap"] is True
    assert reviewed["ats_project_evidence"] is True
    assert reviewed["ats_role_match"] is True


def test_market_report_aggregates_reasons_and_actions():
    lead = review_lead(
        {
            "title": "Junior React Frontend Developer",
            "description": "React, TypeScript, Node.js. Commercial experience required.",
            "experience": "От 1 года",
            "key_skills": ["React", "TypeScript", "Node.js"],
        },
        RESUME,
    )

    report = build_market_report([lead])

    assert "Вакансий проанализировано: 1" in report
    assert "Не хватает технологий или навыков" in report
    assert "Требуется больший стаж" in report
    assert "Работодатель просит коммерческий опыт" in report
    assert "Что сделать:" in report
    assert "не гарантия отказа" in report
    assert "ПЛАН ДЕЙСТВИЙ:" in report
    assert "Можно исправить сразу:" in report
    assert "Нужно подтвердить проектом:" in report
    assert "Нужно освоить дополнительно:" in report


def test_market_report_handles_empty_batch():
    assert "нет вакансий" in build_market_report([])



def test_filter_report_keeps_internal_reasons_separate():
    from ats_evaluator import build_filter_report

    leads = [
        {
            "title": "Junior React Frontend Developer",
            "source": "hh",
            "experience": "Без опыта",
            "salary": {"from": 70000, "currency": "RUR"},
            "description": "Удалённая работа. React, TypeScript.",
        },
        {
            "title": "Junior React Frontend Developer",
            "source": "hh",
            "experience": "Без опыта",
            "salary": {"from": 70000, "currency": "RUR"},
            "work_mode": "office",
            "description": "Работа в офисе. React, TypeScript.",
        },
        {
            "title": "Junior React Frontend Developer",
            "source": "hh",
            "experience": "Без опыта",
            "salary": {"from": 49000, "to": 49000, "currency": "RUR"},
            "description": "Удалённая работа. React, TypeScript.",
        },
    ]

    report = build_filter_report(leads)

    assert "Вакансий проверено внутренним ранкером: 3" in report
    assert "Прошли внутренние фильтры: 1; исключены: 2." in report
    assert "Офисный формат" in report
    assert "Зарплата вне допустимого диапазона" in report
    assert "первая сработавшая причина" in report


def test_required_missing_skills_are_separated_from_general_gaps():
    reviewed = review_lead(
        {
            "title": "Junior React Frontend Developer",
            "description": "Must have Node.js and Jest. React is a plus.",
            "experience": "Без опыта",
            "key_skills": ["Node.js", "Jest", "React"],
        },
        "Junior Frontend Developer. React, JavaScript, HTML, CSS. Учебные проекты.",
    )
    assert "node.js" in reviewed["ats_required_missing_keywords"]
    assert "react" not in reviewed["ats_required_missing_keywords"]



def test_non_frontend_role_cannot_receive_strong_ats_verdict_from_keyword_overlap():
    resume = (
        "Junior Frontend Developer. React, TypeScript, JavaScript, HTML, CSS, "
        "Redux Toolkit, REST API, Git. Personal projects with CRUD and API integration."
    )
    for title in (
        "Senior Ads & SEO Manager (Full-Time, Remote)",
        "Customer Solutions Manager",
    ):
        reviewed = review_lead(
            {
                "title": title,
                "description": (
                    "Remote full-time role. Work with customers and digital products. "
                    "React, JavaScript, TypeScript, HTML, CSS, REST API and Git."
                ),
            },
            resume,
        )
        assert reviewed["ats_role_match"] is False
        assert reviewed["ats_verdict"] != "strong_match"
        assert "не подтверждает целевую Frontend/React роль" in reviewed["ats_recruiter_note"]



def test_manual_review_report_keeps_borderline_junior_out_of_auto_apply():
    from ats_evaluator import build_manual_review_report

    lead = {
        "title": "Frontend Developer",
        "source": "hh",
        "url": "https://hh.ru/vacancy/123456",
        "description": "Удалённая работа. React, TypeScript.",
        "experience": "",
        "ats_score": 66,
        "ats_verdict": "review",
    }

    report = build_manual_review_report([lead])

    assert "отдельная очередь проверки" in report
    assert "НЕ считаются подходящими" in report
    assert "not Junior or 0-3 years" in report
    assert "https://hh.ru/vacancy/123456" in report



def test_filter_report_includes_sample_titles_for_first_fired_reasons():
    from ats_evaluator import build_filter_report

    leads = [
        {
            "title": "Senior React Frontend Engineer",
            "source": "hh",
            "experience": "от 5 лет",
            "description": "Удалённая работа. React, TypeScript.",
            "work_mode": "REMOTE",
        },
        {
            "title": "Junior React Frontend Developer",
            "source": "hh",
            "experience": "Без опыта",
            "description": "Удалённая работа. React, TypeScript.",
            "work_mode": "REMOTE",
        },
    ]

    report = build_filter_report(leads)

    assert "Примеры названий:" in report
    assert "Senior React Frontend Engineer" in report
