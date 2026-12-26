WITH params AS (
 SELECT $__timeFrom()::timestamptz AS lo, $__timeTo()::timestamptz AS hi,
        ${zone:sqlstring}::text AS zone, ${source:sqlstring}::text AS source
), bounded_params AS (
 SELECT * FROM params WHERE hi>lo AND hi-lo<=interval '35 days'
), day_bounds AS (
 SELECT greatest(p.lo, d AT TIME ZONE p.zone) AS lo,
        least(p.hi, (d + interval '1 day') AT TIME ZONE p.zone) AS hi,
        d::date AS day
 FROM bounded_params p CROSS JOIN LATERAL generate_series(
   date_trunc('day',p.lo AT TIME ZONE p.zone),
   date_trunc('day',p.hi AT TIME ZONE p.zone), interval '1 day') d
 WHERE (d AT TIME ZONE p.zone) < p.hi
), days AS (
 SELECT *, extract(epoch FROM lo)*1000000000 AS lo_ns,
           extract(epoch FROM hi)*1000000000 AS hi_ns FROM day_bounds
), raw AS (
 SELECT t.observed_ns::numeric AS end_ns,
   t.observed_ns::numeric-round((t.window_end_elapsed_s::numeric-t.window_start_elapsed_s::numeric)*1000000000) AS start_ns,
   t.positive_energy_estimate_wh::numeric AS pos,
   t.negative_energy_estimate_wh::numeric AS neg,
   t.coverage_s::numeric AS coverage, t.coverage_fraction, t.quality,
   t.discontinuities, t.sign_convention, t.record_origin, t.message_id,
   t.window_start_elapsed_s AS elapsed_start
 FROM telemetry.grid_telemetry t CROSS JOIN bounded_params p
 WHERE t.source_id=p.source AND t.observed_at >= p.lo-interval '1 hour 1 microsecond'
   AND t.observed_at <= p.hi+interval '1 hour 1 microsecond'
), ordered AS (
 SELECT r.*, max(end_ns) OVER (ORDER BY start_ns,end_ns,message_id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS previous_end,
   lag(start_ns) OVER w AS prev_start, lag(end_ns) OVER w AS prev_end,
   lag(elapsed_start) OVER w AS prev_elapsed_start,
   lag(quality) OVER w AS prev_quality, lag(record_origin) OVER w AS prev_origin,
   lag(coverage_fraction) OVER w AS prev_fraction,
   lead(start_ns) OVER w AS next_start
 FROM raw r WINDOW w AS (ORDER BY start_ns,end_ns,message_id)
), context AS (
 SELECT *, lag(previous_end) OVER (ORDER BY start_ns,end_ns,message_id) AS prev_previous_end
 FROM ordered
), transitions AS (
 SELECT *, coalesce(previous_end>start_ns+1000 AND previous_end=prev_end
    AND (prev_previous_end IS NULL OR prev_previous_end<=prev_start+1000)
    AND (next_start IS NULL OR next_start>=end_ns-1000)
    AND prev_start<start_ns AND prev_end<end_ns
    AND elapsed_start=0 AND prev_elapsed_start>0
    AND quality='partial' AND prev_quality='partial'
    AND coverage_fraction<1 AND prev_fraction<1
    AND record_origin='mqtt' AND prev_origin='mqtt'
    AND end_ns-start_ns=prev_end-prev_start
    AND end_ns-start_ns BETWEEN 100000000 AND 3600000000000, false) AS restart_second
 FROM context
), classified AS (
 SELECT *, coalesce(previous_end>start_ns+1000,false) AS incoming_overlap,
   (coalesce(previous_end>start_ns+1000,false) OR coalesce(next_start<end_ns-1000,false)) AS excluded,
   (restart_second OR coalesce(lead(restart_second) OVER (ORDER BY start_ns,end_ns,message_id),false)) AS restart_window
 FROM transitions
), relevant AS (
 SELECT r.* FROM classified r CROSS JOIN bounded_params p
 WHERE r.end_ns>extract(epoch FROM p.lo)*1000000000 AND r.start_ns<extract(epoch FROM p.hi)*1000000000
 ), dated AS (
 SELECT r.*, p.zone,
   (to_timestamp(floor(greatest(r.start_ns,extract(epoch FROM p.lo)*1000000000)/1000000000)::double precision) AT TIME ZONE p.zone)::date AS first_day,
   (to_timestamp(floor(least(r.end_ns,extract(epoch FROM p.hi)*1000000000)/1000000000)::double precision) AT TIME ZONE p.zone)::date AS last_day
 FROM relevant r CROSS JOIN bounded_params p
), pieces AS (
 SELECT b.day, r.message_id,r.pos,r.neg,r.coverage,r.coverage_fraction,
   r.quality,r.discontinuities,r.sign_convention,r.record_origin,r.incoming_overlap,r.excluded,r.restart_window,
   greatest(0,least(b.hi_ns,r.end_ns)-greatest(b.lo_ns,r.start_ns))/1000000000 AS seconds,
   (r.end_ns-r.start_ns)/1000000000 AS duration,
   (r.start_ns<b.lo_ns OR r.end_ns>b.hi_ns) AS boundary_split
 FROM dated r
 CROSS JOIN LATERAL (
   SELECT r.first_day AS day
   UNION ALL
   SELECT g::date FROM generate_series((r.first_day+1)::timestamp,r.last_day::timestamp,interval '1 day') g
   WHERE r.last_day>r.first_day
 ) k
 JOIN days b ON b.day=k.day
 WHERE b.hi_ns>b.lo_ns AND r.end_ns>b.lo_ns AND r.start_ns<b.hi_ns
), daily_values AS MATERIALIZED (
 SELECT s.day,
   count(s.message_id) AS windows,
   sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.pos ELSE s.pos*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE NOT s.excluded)/1000 AS positive_kwh,
   sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.neg ELSE s.neg*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE NOT s.excluded)/1000 AS negative_kwh,
   sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.coverage ELSE s.coverage*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE NOT s.excluded) AS coverage_s,
   count(*) FILTER (WHERE s.incoming_overlap) AS overlap_count,
   count(*) FILTER (WHERE s.excluded) AS excluded_windows,
   count(*) FILTER (WHERE s.restart_window AND s.excluded) AS restart_windows,
   count(*) FILTER (WHERE s.excluded AND NOT s.restart_window) AS unexplained_windows,
   coalesce(sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.pos ELSE s.pos*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE s.excluded),0)/1000 AS excluded_positive_kwh,
   coalesce(sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.neg ELSE s.neg*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE s.excluded),0)/1000 AS excluded_negative_kwh,
   coalesce(sum((CASE WHEN s.seconds=s.duration AND s.duration>0 THEN s.coverage ELSE s.coverage*s.seconds/nullif(s.duration,0) END)) FILTER (WHERE s.excluded),0) AS excluded_coverage_s,
   count(*) FILTER (WHERE s.message_id IS NOT NULL AND (s.duration<=0 OR s.duration>3600 OR s.coverage<0 OR s.coverage>s.duration+0.000002 OR s.pos<0 OR s.neg<0 OR s.sign_convention IS DISTINCT FROM 'unverified' OR s.quality NOT IN ('valid','partial'))) AS invalid_windows,
   count(*) FILTER (WHERE s.coverage_fraction<0.999999 OR s.quality='partial') AS partial_windows,
   coalesce(sum(s.discontinuities),0) AS discontinuities,
   count(*) FILTER (WHERE s.boundary_split) AS split_windows,
   count(*) FILTER (WHERE s.record_origin='mqtt') AS mqtt_windows,
   count(*) FILTER (WHERE s.record_origin='influxdb2') AS imported_windows
 FROM pieces s GROUP BY s.day
), daily AS (
 SELECT d.day, extract(epoch FROM d.hi-d.lo) AS expected_s,
   coalesce(a.windows,0) AS windows,
   a.positive_kwh,
   a.negative_kwh,
   a.coverage_s,
   coalesce(a.overlap_count,0) AS overlap_count,
   coalesce(a.excluded_windows,0) AS excluded_windows,
   coalesce(a.restart_windows,0) AS restart_windows,
   coalesce(a.unexplained_windows,0) AS unexplained_windows,
   coalesce(a.excluded_positive_kwh,0) AS excluded_positive_kwh,
   coalesce(a.excluded_negative_kwh,0) AS excluded_negative_kwh,
   coalesce(a.excluded_coverage_s,0) AS excluded_coverage_s,
   coalesce(a.invalid_windows,0) AS invalid_windows,
   coalesce(a.partial_windows,0) AS partial_windows,
   coalesce(a.discontinuities,0) AS discontinuities,
   coalesce(a.split_windows,0) AS split_windows,
   coalesce(a.mqtt_windows,0) AS mqtt_windows,
   coalesce(a.imported_windows,0) AS imported_windows
 FROM days d LEFT JOIN daily_values a ON a.day=d.day
), assessed AS (
 SELECT *, CASE WHEN windows=0 THEN 'missing'
   WHEN unexplained_windows>0 OR invalid_windows>0 OR coverage_s>expected_s+0.01 THEN 'invalid'
   WHEN excluded_windows>0 OR coalesce(coverage_s,0)<expected_s-0.01 OR partial_windows>0 OR discontinuities>0 THEN 'partial'
   ELSE 'nominal_complete' END AS status
 FROM daily
)
SELECT day, expected_s, windows,
  CASE WHEN status<>'invalid' THEN positive_kwh END AS positive_kwh,
  CASE WHEN status<>'invalid' THEN negative_kwh END AS negative_kwh,
  CASE WHEN windows>0 AND status<>'invalid' THEN coalesce(coverage_s,0) END AS coverage_s,
  CASE WHEN windows>0 AND status<>'invalid' THEN coalesce(coverage_s,0)/nullif(expected_s,0) END AS coverage_ratio,
  overlap_count, excluded_windows, restart_windows, unexplained_windows,
  excluded_positive_kwh, excluded_negative_kwh, excluded_coverage_s, invalid_windows,
  partial_windows, discontinuities, split_windows, mqtt_windows, imported_windows, status,
  CASE WHEN positive_kwh IS NOT NULL AND status<>'invalid' AND count(*) FILTER (WHERE status='invalid') OVER w=0 THEN sum(positive_kwh) FILTER (WHERE status<>'invalid') OVER w END AS cumulative_positive_kwh,
  CASE WHEN negative_kwh IS NOT NULL AND status<>'invalid' AND count(*) FILTER (WHERE status='invalid') OVER w=0 THEN sum(negative_kwh) FILTER (WHERE status<>'invalid') OVER w END AS cumulative_negative_kwh,
  sum(expected_s) OVER w AS cumulative_expected_s,
  sum(CASE WHEN status='invalid' THEN 0 ELSE coalesce(coverage_s,0) END) OVER w AS cumulative_coverage_s,
  sum(CASE WHEN status='invalid' THEN 0 ELSE coalesce(coverage_s,0) END) OVER w/nullif(sum(expected_s) OVER w,0) AS cumulative_coverage_ratio
FROM assessed WINDOW w AS (ORDER BY day ROWS UNBOUNDED PRECEDING) ORDER BY day
