-- Stage 4: Product & revenue impact of AI-extracted issue tags (DuckDB).
-- Python registers: users, events, subscriptions, triage (AI output), area_step (taxonomy mapping).
-- Result: one ranked row per issue tag = Product Roadmap Priority Matrix.
-- Method notes:
--   * "Affected" = user with >=1 feedback item triaged to the tag. "Unaffected" = every other user.
--   * Funnel drop-off (NULL for billing, which only affects already-paying users) = gap in the share of users reaching the funnel step the tag's product area maps to.
--   * Retention (30d) = user has any event >= 30 days after signup.
--   * ARR = MRR * 12. ARR at risk = active ARR x churn-risk weight; churned ARR (canceled subs) is added in full.
--   * Retention excludes right-censored users (day-30 mark after the last observed event).
--   * priority_score = 100 x weighted mean of three components, each scaled 0-1 by its max across issues:
--     ARR impact (churn-weighted active + churned ARR), retention drop (affected vs unaffected), feedback volume.
--     Weights come from config/scoring_config.json.
--   * All ratios are protected with NULLIF / COALESCE. Results are correlational, not causal.

-- Registered by Python from config/scoring_config.json:
--   risk_weight(risk_rank, churn_risk, weight)    churn-risk share of ARR treated as at risk
--   priority_weights(arr_at_risk, retention_delta, feedback_volume)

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
         (weighted_arr_usd + churned_arr_usd) AS arr_impact_usd,
         GREATEST(-COALESCE(retention_affected - retention_unaffected, 0), 0) AS retention_drop
  FROM tag_impact t
), scaled AS (
  SELECT scored.*,
         COALESCE(arr_impact_usd / NULLIF(MAX(arr_impact_usd) OVER (), 0), 0)   AS arr_scaled,
         COALESCE(retention_drop / NULLIF(MAX(retention_drop) OVER (), 0), 0)   AS retention_scaled,
         COALESCE(affected_users / NULLIF(MAX(affected_users) OVER (), 0), 0)   AS volume_scaled
  FROM scored
), final AS (
  SELECT scaled.*,
         100 * (w.arr_at_risk * arr_scaled + w.retention_delta * retention_scaled + w.feedback_volume * volume_scaled)
             / NULLIF(w.arr_at_risk + w.retention_delta + w.feedback_volume, 0) AS priority_score
  FROM scaled CROSS JOIN priority_weights w
)
SELECT RANK() OVER (ORDER BY priority_score DESC, issue_tag) AS priority_rank,
       issue_tag, category, product_area, impact_type, affected_users,
       funnel_step, funnel_rate_affected, funnel_rate_unaffected, funnel_delta,
       retention_affected, retention_unaffected, retention_delta,
       exposed_arr_usd, weighted_arr_usd, churned_arr_usd,
       arr_impact_usd, retention_drop,
       (weighted_arr_usd + churned_arr_usd) / NULLIF(SUM(weighted_arr_usd + churned_arr_usd) OVER (), 0) AS share_of_total_impact,
       priority_score,
       CASE WHEN RANK() OVER (ORDER BY priority_score DESC, issue_tag) <= 3 THEN 'P0'
            WHEN RANK() OVER (ORDER BY priority_score DESC, issue_tag) <= 6 THEN 'P1'
            ELSE 'P2' END AS priority_tier
FROM final;

SELECT * FROM roadmap_matrix ORDER BY priority_rank;
