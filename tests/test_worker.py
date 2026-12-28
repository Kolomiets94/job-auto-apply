from unittest.mock import patch

import worker



def test_salary_review_is_persisted_as_needs_human():
    lead = {
        "source": "hh",
        "title": "Junior React Developer",
        "url": "https://hh.ru/vacancy/123",
        "salary_review_required": True,
    }
    with patch.object(worker, "enqueue", return_value="salary-lead-1") as enqueue, \\
         patch.object(worker, "set_state") as set_state:
        result = worker._hold_for_salary_review(lead)

    enqueue.assert_called_once_with(lead)
    set_state.assert_called_once_with("salary-lead-1", "NEEDS_HUMAN")
    assert result["id"] == "salary-lead-1"
    assert result["status"] == "NEEDS_HUMAN"
    assert result["reason"] == "salary requires manual review"


def test_resume_env_accepts_multiline_inline_text(monkeypatch):
    resume = ("Frontend developer\n" + "React TypeScript HTML CSS " * 20)
    monkeypatch.setenv("RESUME", resume)
    monkeypatch.delenv("RESUME_TEXT", raising=False)
    monkeypatch.delenv("RESUME_FILE", raising=False)
    assert worker.load_resume_text() == resume.strip()


def test_resume_env_reads_existing_text_file(monkeypatch, tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("Frontend developer with React and TypeScript experience.", encoding="utf-8")
    monkeypatch.setenv("RESUME", str(path))
    monkeypatch.delenv("RESUME_TEXT", raising=False)
    monkeypatch.delenv("RESUME_FILE", raising=False)
    assert "React" in worker.load_resume_text()



def test_resume_text_setting_takes_precedence_over_resume_alias(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "preferred resume text")
    monkeypatch.setenv("RESUME", "fallback resume text")
    assert worker.load_resume_text() == "preferred resume text"


def test_invalid_resume_file_fails_closed(monkeypatch, tmp_path):
    path = tmp_path / "resume.rtf"
    path.write_text("A sufficiently long but unsupported resume document.", encoding="utf-8")
    monkeypatch.setenv("RESUME", str(path))
    monkeypatch.delenv("RESUME_TEXT", raising=False)
    monkeypatch.delenv("RESUME_FILE", raising=False)
    assert worker.load_resume_text() == ""


def test_collect_all_deduplicates_urls(monkeypatch):
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    same = {"source": "hh", "title": "React Junior", "url": "https://example.com/1"}
    other = {"source": "remoteok", "title": "Frontend", "url": "https://example.com/2"}

    with patch.object(worker, "hh_search", return_value=[same]), \
         patch.object(worker, "hh_search_hybrid", return_value=[]), \
         patch.object(worker, "remoteok", return_value=[same, other]), \
         patch.object(worker, "collect_freelance", return_value=[]), \
         patch.object(worker, "collect_peopleperhour", return_value=[]), \
         patch.object(worker, "collect_prolinker", return_value=[]), \
             patch.object(worker, "collect_weblancer", return_value=[]), \
             patch.object(worker, "collect_freelancer_com", return_value=[]), \
         patch.object(worker, "collect_freelancehunt", return_value=[]):
        leads = worker.collect_all()

    urls = [lead["url"] for lead in leads]
    assert urls.count("https://example.com/1") == 1
    assert "https://example.com/2" in urls


def test_collect_all_isolates_source_failures(monkeypatch):
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    lead = {"source": "remoteok", "title": "React", "url": "https://example.com/ok"}

    with patch.object(worker, "hh_search", side_effect=RuntimeError("boom")), \
         patch.object(worker, "hh_search_hybrid", return_value=[]), \
         patch.object(worker, "remoteok", return_value=[lead]), \
         patch.object(worker, "collect_freelance", side_effect=RuntimeError("boom")), \
         patch.object(worker, "collect_peopleperhour", return_value=[]), \
         patch.object(worker, "collect_prolinker", return_value=[]), \
         patch.object(worker, "collect_weblancer", return_value=[]), \
         patch.object(worker, "collect_freelancer_com", return_value=[]), \
         patch.object(worker, "collect_freelancehunt", return_value=[]):
        leads = worker.collect_all()

    assert leads == [lead]


def test_hh_block_without_session_stops_repeated_queries_but_other_sources_continue(monkeypatch):
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    lead = {"source": "remoteok", "title": "Junior React", "url": "https://example.com/job"}
    with patch.object(worker, "hh_search", side_effect=worker.HHAccessUnavailable("HH API HTTP 403; browser session missing")) as hh, \
         patch.object(worker, "hh_search_hybrid", return_value=[]), \
         patch.object(worker, "remoteok", return_value=[lead]), \
         patch.object(worker, "collect_freelance", return_value=[]), \
         patch.object(worker, "collect_freelancehunt", return_value=[]), \
         patch.object(worker, "collect_weblancer", return_value=[]), \
         patch.object(worker, "collect_freelancer_com", return_value=[]):
        assert worker.collect_all() == [lead]
    assert hh.call_count == 1
    assert len(worker.COLLECTION_ERRORS) == 1


def test_run_keeps_no_email_lead_for_confirmation():
    lead = {
        "source": "test",
        "category": "freelance",
        "title": "React landing page",
        "description": "React TypeScript landing page",
        "url": "https://example.com/project",
        "profit_score": 80,
        "eligible": True,
        "matched_skills": ["react", "typescript"],
    }

    with patch.object(worker, "collect_all", return_value=[lead]), \
         patch.object(worker, "rank_leads", return_value=[lead]), \
         patch.object(worker, "enqueue", return_value="lead-1"), \
         patch.object(worker, "set_state") as set_state:
        result = worker.run()

    assert result["results"][0]["status"] == "NEEDS_HUMAN"
    assert result["results"][0]["reason"] == "verified_resume_missing"
    set_state.assert_called_once_with("lead-1", "NEEDS_HUMAN")


def test_prioritize_actionable_leads(monkeypatch):
    monkeypatch.delenv("FREELANCEHUNT_TOKEN", raising=False)
    leads = [
        {"source": "prolinker_firecrawl", "title": "React project"},
        {"source": "fl_ru", "paid_bid": True, "title": "Paid bid"},
        {"source": "hh", "title": "Junior QA"},
        {"source": "remote_job_ru", "title": "Junior frontend"},
        {"source": "jobicy", "apply_email": "jobs@example.com", "title": "Junior React"},
        {"source": "prolinker_firecrawl", "title": "Email project", "apply_email": "client@example.com"},
    ]
    prioritized = worker.prioritize_actionable_leads(leads)
    assert [x["title"] for x in prioritized] == [
        "Junior React", "Junior frontend", "Junior QA", "React project",
        "Email project", "Paid bid",
    ]



def test_freelance_is_only_a_fallback_when_no_employment_matches():
    job = {"source": "hh", "title": "Junior React Developer", "profit_score": 65}
    freelance = {"source": "freelancer_com", "title": "React landing page", "profit_score": 99}

    selected, jobs, freelance_leads = worker.select_primary_leads([freelance, job])
    assert selected == jobs == [job]
    assert freelance_leads == [freelance]

    selected, jobs, freelance_leads = worker.select_primary_leads([freelance])
    assert selected == freelance_leads == [freelance]
    assert jobs == []

def test_freelancehunt_api_priority_requires_token(monkeypatch):
    lead = {"source": "freelancehunt", "can_api_bid": True}
    monkeypatch.delenv("FREELANCEHUNT_TOKEN", raising=False)
    assert worker._application_priority(lead) == 1
    monkeypatch.setenv("FREELANCEHUNT_TOKEN", "test")
    monkeypatch.setenv("AUTO_FREELANCE_APPLY", "1")
    assert worker._application_priority(lead) == 0


def test_role_priority_is_preserved_over_channel_priority():
    leads = [
        {"source": "hh", "title": "Junior QA Engineer"},
        {"source": "hh", "title": "Junior HTML CSS верстальщик"},
        {"source": "jobicy", "title": "Junior Frontend Developer"},
        {"source": "hh", "title": "Junior React Developer"},
    ]
    result = worker.prioritize_actionable_leads(leads)
    assert [item["title"] for item in result] == [
        "Junior React Developer", "Junior Frontend Developer",
        "Junior HTML CSS верстальщик", "Junior QA Engineer",
    ]


def test_two_challenges_pause_browser_but_allow_email(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "JavaScript HTML CSS учебные проекты")
    monkeypatch.setenv("AUTO_APPLY_APPROVED", "1")
    leads = [
        {"source": "remote_job_ru", "category": "frontend", "title": f"Junior React {i}",
         "url": f"https://remote-job.ru/vacancy/show/{i}/react"} for i in (1, 2, 3)
    ]
    leads.append({"source": "hh", "category": "qa", "title": "Junior Manual QA",
                  "url": "https://hh.ru/vacancy/123"})
    leads.append({"source": "jobicy", "category": "frontend", "title": "Junior React email",
                  "url": "https://jobicy.com/jobs/4", "apply_email": "jobs@example.com"})
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    monkeypatch.setenv("AUTO_APPLY_QA", "1")
    monkeypatch.setattr("lead_enrichment.enrich_lead", lambda lead: lead)
    with patch.object(worker, "collect_all", return_value=leads), \
         patch.object(worker, "queued_leads", return_value=[]), \
         patch.object(worker, "enqueue", side_effect=lambda lead: lead["url"]), \
         patch.object(worker, "rank_leads", return_value=leads), \
         patch.object(worker, "apply_resume_matching", side_effect=lambda items: items), \
         patch.object(worker, "was_submitted", return_value=False), \
         patch.object(worker, "submitted_today", return_value=0), \
         patch.object(worker, "set_state"), \
         patch.object(worker, "send_message", return_value={"status": "SENT"}), \
         patch.object(worker, "should_notify", return_value=False), \
         patch.object(worker, "claim_for_application", return_value=True), \
         patch.object(worker, "dispatch", side_effect=[
             {"status": "NEEDS_HUMAN", "reason": "remote_job_turnstile_required"},
             {"status": "NEEDS_HUMAN", "reason": "remote_job_turnstile_required"},
             {"status": "SUBMITTED", "reason": "browser_hh_sent"},
             {"status": "SUBMITTED", "reason": "email_sent"},
         ]) as dispatch:
        report = worker.run()
    assert dispatch.call_count == 4
    assert [item["reason"] for item in report["results"]] == [
        "remote_job_turnstile_required", "remote_job_turnstile_required",
        "browser_challenge_pause", "browser_hh_sent", "email_sent",
    ]
    assert report["stats"]["captcha_count"] == 2
    assert report["stats"]["browser_challenge_paused"] == 1
    assert report["stats"]["submitted"] == 2
    assert report["stats"]["paused_browser_hosts"] == ["remote-job.ru"]
    assert report["stats"]["email_submitted_after_browser_pause"] == 1
    assert report["stats"]["paid_placements_ranked"] == 0


def test_draft_run_prepares_letter_without_dispatch_or_state_change(monkeypatch):
    lead = {"source": "hh", "category": "frontend", "title": "Junior React Developer",
            "url": "https://hh.ru/vacancy/1234", "description": "React", "match_score": 90}
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("RESUME_TEXT", "JavaScript HTML CSS учебные проекты")
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    monkeypatch.setattr("lead_enrichment.enrich_lead", lambda item: item)
    with patch.object(worker, "collect_all", return_value=[lead]), \
         patch.object(worker, "queued_leads", return_value=[]), \
         patch.object(worker, "enqueue", return_value="1234"), \
         patch.object(worker, "rank_leads", return_value=[lead]), \
         patch.object(worker, "apply_resume_matching", side_effect=lambda items: items), \
         patch.object(worker, "was_submitted", return_value=False), \
         patch.object(worker, "submitted_today", return_value=0), \
         patch.object(worker, "set_state") as set_state, \
         patch.object(worker, "claim_for_application", return_value=True), \
         patch.object(worker, "dispatch") as dispatch, \
         patch.object(worker, "send_notification", return_value={"status": "SENT"}) as alert, \
         patch.object(worker, "send_message", return_value={"status": "SENT"}) as send_message:
        report = worker.run()
    send_message.assert_not_called()
    assert report["summary_delivery"] == {"status": "SKIPPED", "reason": "dry_run_notifications_disabled"}
    assert report["stats"]["submitted"] == 0
    assert report["stats"]["drafted"] == 1
    assert report["results"][0]["status"] == "DRAFT"
    assert "https://github.com/Kolomiets94/" in report["results"][0]["proposal"]
    assert report["stats"]["notifications_sent"] == 0
    alert.assert_not_called()
    dispatch.assert_not_called()
    set_state.assert_not_called()




def test_dispatcher_itself_blocks_live_actions_without_global_approval(monkeypatch):
    from application_dispatcher import dispatch
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)
    with patch("application_dispatcher.application_time_allowed", return_value=True), \
         patch("application_dispatcher._send_email") as send_email, \
         patch("application_dispatcher.dispatch_browser") as browser:
        result = dispatch({"source": "jobicy", "apply_email": "jobs@example.com"}, "draft")
    assert result == {"status": "SKIPPED", "reason": "auto_apply_not_approved"}
    send_email.assert_not_called()
    browser.assert_not_called()

def test_live_dispatch_requires_explicit_global_approval(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "JavaScript HTML CSS учебные проекты")
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)
    lead = {"source": "jobicy", "category": "frontend", "title": "Junior React Developer",
            "url": "https://jobicy.com/jobs/approval-gate", "description": "React"}
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    monkeypatch.setattr("lead_enrichment.enrich_lead", lambda item: item)
    with patch.object(worker, "collect_all", return_value=[lead]), \
         patch.object(worker, "queued_leads", return_value=[]), \
         patch.object(worker, "enqueue", return_value="approval-gate"), \
         patch.object(worker, "rank_leads", return_value=[lead]), \
         patch.object(worker, "apply_resume_matching", side_effect=lambda items: items), \
         patch.object(worker, "was_submitted", return_value=False), \
         patch.object(worker, "submitted_today", return_value=0), \
         patch.object(worker, "set_state"), \
         patch.object(worker, "claim_for_application", return_value=True), \
         patch.object(worker, "dispatch") as dispatch, \
         patch.object(worker, "send_message", return_value={"status": "SENT"}):
        report = worker.run()
    dispatch.assert_not_called()
    assert report["stats"]["submitted"] == 0
    assert report["stats"]["drafted"] == 1
    assert report["results"][0]["status"] == "DRAFT"

def test_total_hourly_cap_counts_across_job_and_freelance(monkeypatch):
    monkeypatch.setenv("RESUME_TEXT", "JavaScript HTML CSS учебные проекты")
    monkeypatch.setenv("AUTO_APPLY_APPROVED", "1")
    leads = [
        {"source": "jobicy", "category": "frontend", "title": "Junior React",
         "url": "https://example.com/job", "apply_email": "jobs@example.com"},
        {"source": "freelancehunt", "category": "freelance", "title": "React landing",
         "url": "https://example.com/project", "can_api_bid": True},
    ]
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.setenv("HOURLY_TOTAL_LIMIT", "1")
    monkeypatch.setenv("FREELANCEHUNT_TOKEN", "test")
    monkeypatch.setenv("AUTO_FREELANCE_APPLY", "1")
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    monkeypatch.setattr("lead_enrichment.enrich_lead", lambda item: item)
    with patch.object(worker, "collect_all", return_value=leads), \
         patch.object(worker, "collect_freelance_all", return_value=[]) as freelance_collect, \
         patch.object(worker, "queued_leads", return_value=[]), \
         patch.object(worker, "enqueue", side_effect=lambda item: item["url"]), \
         patch.object(worker, "rank_leads", return_value=[leads[0]]), \
         patch.object(worker, "apply_resume_matching", side_effect=lambda items: items), \
         patch.object(worker, "was_submitted", return_value=False), \
         patch.object(worker, "submitted_today", return_value=0), \
         patch.object(worker, "set_state"), \
         patch.object(worker, "claim_for_application", return_value=True), \
         patch.object(worker, "dispatch", return_value={"status": "SUBMITTED", "reason": "email_sent"}) as dispatch, \
         patch.object(worker, "send_message", return_value={"status": "SENT"}):
        report = worker.run()
    assert dispatch.call_count == 1
    assert report["stats"]["submitted"] == 1
    assert report["stats"]["submitted_by_role"]["frontend"] == 1
    assert report["stats"]["freelance_found"] == 0
    assert report["stats"]["freelance_ranked"] == 0
    assert len(report["results"]) == 1
    freelance_collect.assert_not_called()



def test_collect_all_does_not_touch_freelance_sources(monkeypatch):
    monkeypatch.setattr(worker, "JOB_COLLECTORS", ())
    with patch.object(worker, "hh_search", return_value=[]), \
         patch.object(worker, "hh_search_hybrid", return_value=[]), \
         patch.object(worker, "remoteok", return_value=[]), \
         patch.object(worker, "collect_freelance", side_effect=AssertionError("freelance called")), \
         patch.object(worker, "collect_freelancehunt", side_effect=AssertionError("freelance called")), \
         patch.object(worker, "collect_weblancer", side_effect=AssertionError("freelance called")), \
         patch.object(worker, "collect_freelancer_com", side_effect=AssertionError("freelance called")):
        assert worker.collect_all() == []


def test_collect_freelance_all_deduplicates_only_when_requested(monkeypatch):
    same = {"source": "freelancer_com", "title": "React landing", "url": "https://example.com/project"}
    monkeypatch.setattr(worker, "COLLECTION_RAW_COUNT", 0)
    with patch.object(worker, "collect_freelance", return_value=[same]), \
         patch.object(worker, "collect_freelancehunt", return_value=[same]), \
         patch.object(worker, "collect_weblancer", return_value=[]), \
         patch.object(worker, "collect_freelancer_com", return_value=[]):
        leads = worker.collect_freelance_all()
    assert leads == [same]
    assert worker.COLLECTION_RAW_COUNT == 2



def test_build_job_source_diagnostics_reports_funnel_and_rejection_reasons():
    candidates = [
        {"source": "hh", "title": "Junior React Developer"},
        {"source": "hh", "title": "Junior Frontend Developer"},
        {"source": "jobicy", "title": "Junior React Developer"},
    ]
    enriched = [
        {**candidates[0], "enriched": True},
        {**candidates[1], "enrichment_error": "source_http_403"},
        {**candidates[2], "unavailable": True, "enrichment_error": "vacancy_unavailable"},
    ]
    assessed = [
        {**candidates[0], "description": "React TypeScript", "work_mode": "office"},
        {**candidates[1], "description": "React TypeScript", "work_mode": "remote"},
    ]

    result = worker.build_job_source_diagnostics(candidates, enriched, assessed)

    assert result["hh"]["candidate_count"] == 2
    assert result["hh"]["enriched_count"] == 1
    assert result["hh"]["assessed_count"] == 2
    assert result["hh"]["eligible_count"] == 1
    assert result["hh"]["rejected_reasons"] == {
        "office work is excluded; fully remote only": 1
    }
    assert result["hh"]["enrichment_errors"] == {"source_http_403": 1}
    assert result["jobicy"]["unavailable_count"] == 1
    assert result["jobicy"]["assessed_count"] == 0
    assert "description" not in str(result)
    assert "url" not in str(result)


def test_build_rejection_reason_summary_aggregates_roles_and_limits_output():
    result = worker.build_rejection_reason_summary({
        "frontend": {"rejected_reasons": {
            "office work is excluded; fully remote only": 4,
            "not Junior or 0-3 years": 2,
        }},
        "layout": {"rejected_reasons": {
            "office work is excluded; fully remote only": 3,
            "layout entry level not confirmed": 1,
        }},
        "qa": {"rejected_reasons": {"non-target QA role": 5}},
    }, limit=3)

    assert result == [
        ("Жёсткие ограничения", [("офисный формат", 7)]),
        ("Несоответствие профилю", [
            ("QA — не целевая роль", 5),
            ("не подтверждён уровень Junior / 0–3 года", 2),
        ]),
    ]


def test_build_rejection_reason_summary_handles_empty_diagnostics():
    assert worker.build_rejection_reason_summary({}) == []


def test_dispatch_result_validation_rejects_unknown_status_and_unverified_submission():
    assert worker._validate_dispatch_result({"status": "SUCCESS", "reason": "clicked"}) == {
        "status": "NEEDS_CONFIRMATION", "reason": "unknown_dispatch_status"
    }
    assert worker._validate_dispatch_result({"status": "SUBMITTED", "reason": "button_clicked"}) == {
        "status": "NEEDS_CONFIRMATION", "reason": "submission_confirmation_unrecognized"
    }
    assert worker._validate_dispatch_result({"status": "SUBMITTED"}) == {
        "status": "NEEDS_CONFIRMATION", "reason": "dispatch_reason_missing"
    }


def test_dispatch_result_validation_accepts_known_confirmed_channels():
    for reason in worker.CONFIRMED_SUBMISSION_REASONS:
        result = worker._validate_dispatch_result({"status": "submitted", "reason": reason, "id": "x"})
        assert result["status"] == "SUBMITTED"
        assert result["reason"] == reason
        assert result["id"] == "x"


def test_dispatch_result_validation_rejects_non_mapping_result():
    assert worker._validate_dispatch_result(None) == {
        "status": "FAILED", "reason": "invalid_dispatch_result"
    }
