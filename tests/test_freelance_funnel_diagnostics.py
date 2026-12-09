from worker import build_job_source_diagnostics


def test_freelance_source_diagnostics_explain_ranker_rejections():
    candidate = {
        "source": "fl_ru",
        "title": "SEO consultant",
        "url": "https://www.fl.ru/projects/123/seo/",
        "description": "SEO promotion and analytics",
    }
    enriched = [{**candidate, "enriched": True}]
    diagnostics = build_job_source_diagnostics([candidate], enriched, enriched)

    assert diagnostics["fl_ru"]["candidate_count"] == 1
    assert diagnostics["fl_ru"]["enriched_count"] == 1
    assert diagnostics["fl_ru"]["assessed_count"] == 1
    assert diagnostics["fl_ru"]["eligible_count"] == 0
    assert diagnostics["fl_ru"]["rejected_reasons"] == {
        "freelance title outside demonstrated stack": 1
    }


def test_freelance_source_diagnostics_keep_unavailable_and_enrichment_errors():
    candidate = {
        "source": "freelancehunt",
        "title": "React landing page",
        "url": "https://freelancehunt.com/project/123/",
    }
    enriched = [{
        **candidate,
        "unavailable": True,
        "enrichment_error": "source_http_404",
    }]
    diagnostics = build_job_source_diagnostics([candidate], enriched, [])

    assert diagnostics["freelancehunt"]["candidate_count"] == 1
    assert diagnostics["freelancehunt"]["enriched_count"] == 0
    assert diagnostics["freelancehunt"]["unavailable_count"] == 1
    assert diagnostics["freelancehunt"]["assessed_count"] == 0
    assert diagnostics["freelancehunt"]["enrichment_errors"] == {
        "source_http_404": 1
    }
