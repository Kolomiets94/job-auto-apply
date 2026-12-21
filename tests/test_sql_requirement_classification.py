import unittest

from profit_ranker import rank_lead


def frontend_job(description):
    return {
        "title": "Junior React Frontend Developer",
        "description": description,
        "experience": "0-1 years",
        "source": "remoteok",
        "location": "Russia",
        "salary": "60000 RUB",
    }


class SQLRequirementClassificationTests(unittest.TestCase):
    def test_optional_sql_advantage_does_not_block(self):
        result = rank_lead(frontend_job("Remote role. SQL is an advantage. React required."))
        self.assertTrue(result["eligible"])
        self.assertNotIn("manual_review_required", result)

    def test_russian_optional_sql_wording_does_not_block(self):
        result = rank_lead(frontend_job("Удалённая работа. Знание SQL будет преимуществом. React обязателен."))
        self.assertTrue(result["eligible"])
        self.assertNotIn("manual_review_required", result)

    def test_explicit_mandatory_sql_stays_blocked(self):
        result = rank_lead(frontend_job("Remote role. SQL is required. React required."))
        self.assertFalse(result["eligible"])
        self.assertEqual(result["rank_reason"], "SQL outside confirmed stack")

    def test_unqualified_sql_mention_stays_for_manual_review(self):
        result = rank_lead(frontend_job("Remote role. Experience with SQL databases. React required."))
        self.assertFalse(result["eligible"])
        self.assertEqual(result["manual_review_reason"], "SQL requirement is ambiguous")


if __name__ == "__main__":
    unittest.main()
