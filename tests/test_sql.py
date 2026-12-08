from src import impact


def con_for(p):
    return impact.connect(p["data"], p["out"] / "triage_results.jsonl")


def test_zero_orphan_user_ids(pipeline):
    con = con_for(pipeline)
    for table in ("events", "subscriptions", "triage"):
        n = con.execute(
            f"SELECT COUNT(*) FROM {table} t LEFT JOIN users u USING (user_id) WHERE u.user_id IS NULL"
        ).fetchone()[0]
        assert n == 0, f"{table} has orphan user_ids"


def test_unique_keys(pipeline):
    con = con_for(pipeline)
    assert con.execute("SELECT COUNT(*) - COUNT(DISTINCT user_id) FROM users").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) - COUNT(DISTINCT feedback_id) FROM triage").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) - COUNT(DISTINCT user_id) FROM subscriptions").fetchone()[0] == 0


def test_sql_uses_nullif_protection():
    assert "NULLIF" in impact.SQL_PATH.read_text()


def test_matrix_is_ranked_and_sane(pipeline):
    rows = impact.run_sql(con_for(pipeline))
    assert rows
    assert [r["priority_rank"] for r in rows] == sorted(r["priority_rank"] for r in rows)
    scores = [r["priority_score"] for r in rows]
    assert scores == sorted(scores, reverse=True)
    for r in rows:
        assert r["affected_users"] > 0 and r["exposed_arr_usd"] >= 0
        assert r["weighted_arr_usd"] <= r["exposed_arr_usd"] + 1e-9
        assert r["impact_type"] == ("Revenue Opportunity" if r["category"] == "feature_request" else "ARR at Risk")
    assert abs(sum(r["share_of_total_impact"] or 0 for r in rows) - 1.0) < 1e-6


def test_empty_triage_has_no_division_errors(pipeline):
    con = con_for(pipeline)
    con.execute("TRUNCATE TABLE triage")
    assert impact.run_sql(con) == []


def test_zero_arr_does_not_divide_by_zero(pipeline):
    con = con_for(pipeline)
    con.execute("UPDATE subscriptions SET mrr_usd = 0 WHERE user_id IS NOT NULL")
    rows = impact.run_sql(con)
    assert rows and all(r["share_of_total_impact"] is None for r in rows)


def test_report_written(pipeline):
    rows = impact.run(pipeline["data"], pipeline["out"], pipeline["root"] / "reports")
    assert (pipeline["root"] / "reports" / "roadmap_prioritization.md").read_text().startswith("# Product Roadmap")
    assert len(rows) <= 12


def test_churned_arr_counts_in_priority_and_right_censoring(pipeline):
    con = con_for(pipeline)
    # A user who signed up too recently to have a 30-day outcome must be excluded, not counted as churned.
    con.execute("INSERT INTO users VALUES ('u9999', '2026-06-25', 'US', 'organic', '1-10')")
    con.execute("INSERT INTO events VALUES ('u9999', 'signup', '2026-06-25 09:00:00')")
    con.execute("INSERT INTO subscriptions VALUES ('s9999', 'u9999', 'free', 0, '2026-06-25', NULL, 'active')")
    rows = impact.run_sql(con)
    assert con.execute("SELECT retained_30d FROM user_outcomes WHERE user_id = 'u9999'").fetchone()[0] is None
    # Fully-churned issues must not rank on a zero score.
    for r in rows:
        if r["churned_arr_usd"] > 0:
            assert r["priority_score"] > 0


def test_billing_issue_users_are_paying_users(pipeline):
    con = con_for(pipeline)
    n = con.execute("""
        SELECT COUNT(*) FROM triage t JOIN subscriptions s USING (user_id)
        WHERE t.product_area = 'billing' AND s.plan = 'free' AND t.normalized_issue_tag <> 'unclassified'
          AND t.category = 'billing_friction' AND t.source <> 'x'
    """).fetchone()[0]
    assert n < 5  # only mock misclassification noise, never systematic
