-- Stage 4: Product & revenue impact of AI-extracted issue tags (DuckDB).
-- Python registers: users, events, subscriptions, triage (AI output), area_step (taxonomy mapping).
-- Result: one ranked row per issue tag = Product Roadmap Priority Matrix.
-- Method notes:
--   * "Affected" = user with >=1 feedback item triaged to the tag. "Unaffected" = every other user.
--   * Funnel drop-off (NULL for billing, which only affects already-paying users) = gap in the share of users reaching the funnel step the tag's product area maps to.
--   * Retention (30d) = user has any event >= 30 days after signup.
--   * ARR = MRR * 12. ARR at risk = active ARR x churn-risk weight; churned ARR (canceled subs) is added in full.
--   * Retention excludes right-censored users (day-30 mark after the last observed event).
--   * All ratios are protected with NULLIF / COALESCE. Results are correlational, not causal.

CREATE OR REPLACE TEMP VIEW risk_weight AS
SELECT * FROM (VALUES (3, 'high', 0.60), (2, 'medium', 0.30), (1, 'low', 0.10)) t(risk_rank, churn_risk, weight);

-- One row per (user, tag): worst churn risk seen and number of mentions.
CREATE OR REPLACE TEMP VIEW issue_user AS
SELECT user_id,
       normalized_issue_tag AS issue_tag,
       MAX(CASE churn_risk WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END) AS risk_rank,
       COUNT(*) AS mentions
FROM triage
WHERE normalized_issue_tag <> 'unclassified'
GROUP BY 1, 2;

CREATE OR REPLACE TEMP VIEW tag_meta AS
SELECT normalized_issue_tag AS issue_tag,
       MODE(category) AS category,
       MODE(product_area) AS product_area
FROM triage
WHERE normalized_issue_tag <> 'unclassified'
GROUP BY 1;

CREATE OR REPLACE TEMP VIEW user_steps AS
SELECT DISTINCT user_id, event_name FROM events;

CREATE OR REPLACE TEMP VIEW user_outcomes AS
SELECT u.user_id,
       COALESCE(s.status, 'none') AS sub_status,
       COALESCE(s.mrr_usd, 0) * 12 AS arr_usd,
       COALESCE(s.status = 'active', FALSE) AS is_active,
       COALESCE(s.status = 'canceled', FALSE) AS is_canceled,
       -- Right-censoring: users whose day-30 mark is after the last observed event are excluded (NULL).
       CASE WHEN CAST(u.signup_date AS TIMESTAMP) + INTERVAL 30 DAY > (SELECT MAX(CAST(event_ts AS TIMESTAMP)) FROM events)
            THEN NULL
            ELSE EXISTS (
              SELECT 1 FROM events e
              WHERE e.user_id = u.user_id
                AND CAST(e.event_ts AS TIMESTAMP) >= CAST(u.signup_date AS TIMESTAMP) + INTERVAL 30 DAY)
       END AS retained_30d
FROM users u
LEFT JOIN subscriptions s USING (user_id);

-- tag x user grid with the affected flag and funnel outcome.
CREATE OR REPLACE TEMP VIEW impact_grid AS
SELECT m.issue_tag, m.category, m.product_area, a.funnel_step,
       o.user_id, o.arr_usd, o.is_active, o.is_canceled, o.retained_30d,
       (iu.user_id IS NOT NULL) AS affected,
       COALESCE(iu.risk_rank, 0) AS risk_rank,
       CASE WHEN a.funnel_step IS NULL THEN NULL ELSE (st.user_id IS NOT NULL) END AS reached_step
FROM tag_meta m
LEFT JOIN area_step a ON a.product_area = m.product_area  -- unmapped areas (billing) get no funnel metric
CROSS JOIN user_outcomes o
LEFT JOIN issue_user iu ON iu.user_id = o.user_id AND iu.issue_tag = m.issue_tag
LEFT JOIN user_steps st ON st.user_id = o.user_id AND st.event_name = a.funnel_step;

CREATE OR REPLACE TEMP VIEW tag_impact AS
SELECT g.issue_tag, g.category, g.product_area, g.funnel_step,
       COUNT(*) FILTER (WHERE g.affected)                              AS affected_users,
       COUNT(*) FILTER (WHERE NOT g.affected)                          AS unaffected_users,
       -- (a) funnel drop-off correlation
       AVG(g.reached_step::INT) FILTER (WHERE g.affected)              AS funnel_rate_affected,
       AVG(g.reached_step::INT) FILTER (WHERE NOT g.affected)          AS funnel_rate_unaffected,
       -- (b) 30-day retention delta
       AVG(g.retained_30d::INT) FILTER (WHERE g.affected)              AS retention_affected,
       AVG(g.retained_30d::INT) FILTER (WHERE NOT g.affected)          AS retention_unaffected,
       -- (c) ARR exposure
       COALESCE(SUM(g.arr_usd) FILTER (WHERE g.affected AND g.is_active), 0)   AS exposed_arr_usd,
       COALESCE(SUM(g.arr_usd * w.weight) FILTER (WHERE g.affected AND g.is_active), 0) AS weighted_arr_usd,
       COALESCE(SUM(g.arr_usd) FILTER (WHERE g.affected AND g.is_canceled), 0) AS churned_arr_usd
FROM impact_grid g
LEFT JOIN risk_weight w ON w.risk_rank = g.risk_rank
GROUP BY 1, 2, 3, 4;

CREATE OR REPLACE TEMP VIEW roadmap_matrix AS
WITH scored AS (
  SELECT t.*,
         funnel_rate_affected - funnel_rate_unaffected AS funnel_delta,
         retention_affected - retention_unaffected     AS retention_delta,
         CASE WHEN category = 'feature_request' THEN 'Revenue Opportunity' ELSE 'ARR at Risk' END AS impact_type,
         -- priority = (churn-weighted ARR still at risk + ARR already lost), scaled up by how much worse
         -- affected users retain / convert. Churned ARR counts in full so fully-churned issues are not hidden.
         (weighted_arr_usd + churned_arr_usd) * (1
             + GREATEST(-COALESCE(retention_affected - retention_unaffected, 0), 0)
             + GREATEST(-COALESCE(funnel_rate_affected - funnel_rate_unaffected, 0), 0)) AS priority_score
  FROM tag_impact t
)
SELECT RANK() OVER (ORDER BY priority_score DESC, issue_tag) AS priority_rank,
       issue_tag, category, product_area, impact_type, affected_users,
       funnel_step, funnel_rate_affected, funnel_rate_unaffected, funnel_delta,
       retention_affected, retention_unaffected, retention_delta,
       exposed_arr_usd, weighted_arr_usd, churned_arr_usd,
       (weighted_arr_usd + churned_arr_usd) / NULLIF(SUM(weighted_arr_usd + churned_arr_usd) OVER (), 0) AS share_of_total_impact,
       priority_score,
       CASE WHEN RANK() OVER (ORDER BY priority_score DESC, issue_tag) <= 3 THEN 'P0'
            WHEN RANK() OVER (ORDER BY priority_score DESC, issue_tag) <= 6 THEN 'P1'
            ELSE 'P2' END AS priority_tier
FROM scored;

SELECT * FROM roadmap_matrix ORDER BY priority_rank;
