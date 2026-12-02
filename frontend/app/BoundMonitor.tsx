
"use client";

import {
  useState,
  useEffect,
  useRef,
  useCallback
} from "react";

type Resource = {
  resource: string;
  action: string;
  available: boolean;
  limit: number;
  used: number | null;
  remaining: number | null;
  lifetime_admissions: number | null;
  next_recovery_seconds: number | null;
  full_recovery_seconds: number | null;
  status: string;
};

type Snapshot = {
  timestamp: string;
  collection_time_ms: number;

  policy: {
    principal: string;
    limit_per_resource: number;
    window_seconds: number;
    type: string;
  };

  resources: Resource[];

  summary: {
    available_registries: number;
    total_resources: number;
    active_admissions: number | null;
    remaining_capacity: number | null;
    lifetime_admissions: number | null;
    exhausted_resources: number | null;
  };
};

function fmt(value: number | null | undefined) {
  return value ?? "—";
}

function duration(seconds: number | null) {

  if (seconds === null) return "—";

  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;

  return `${minutes}m ${remaining}s`;
}

export default function BoundMonitor({
  paused
}: {
  paused: boolean;
}) {

  const [data, setData] =
    useState<Snapshot | null>(null);

  const [error, setError] = useState("");

  const [loading, setLoading] = useState(false);

  const [now, setNow] = useState(Date.now());

  const busy = useRef(false);

  const refresh = useCallback(async () => {

    if (busy.current) return;

    busy.current = true;
    setLoading(true);

    try {

      const response = await fetch("/api/bound", {
        cache: "no-store",
        signal: AbortSignal.timeout(18000)
      });

      if (!response.ok) {
        throw new Error("Bound unavailable");
      }

      setData(await response.json());
      setNow(Date.now());
      setError("");

    } catch {

      setError("Unable to collect budget telemetry.");

    } finally {

      busy.current = false;
      setLoading(false);

    }

  }, []);

  useEffect(() => {

    const timer = setInterval(
      () => setNow(Date.now()),
      1000
    );

    return () => clearInterval(timer);

  }, []);

  useEffect(() => {

    if (paused) return;

    void refresh();

    const timer = setInterval(
      () => void refresh(),
      5000
    );

    return () => clearInterval(timer);

  }, [paused, refresh]);

  const summary = data?.summary;

  const age = data
    ? Math.max(
        0,
        (now - new Date(data.timestamp).getTime()) / 1000
      )
    : null;

  const stale = age !== null && age > 20;

  const metrics = [
    {
      label: "Active admissions",
      value: fmt(summary?.active_admissions)
    },
    {
      label: "Remaining capacity",
      value: fmt(summary?.remaining_capacity)
    },
    {
      label: "Exhausted resources",
      value: fmt(summary?.exhausted_resources)
    },
    {
      label: "Lifetime admissions",
      value: fmt(summary?.lifetime_admissions)
    },
    {
      label: "Available registries",
      value: summary
        ? `${summary.available_registries}/${summary.total_resources}`
        : "—"
    },
    {
      label: "Policy window",
      value: data
        ? `${data.policy.window_seconds}s`
        : "—"
    }
  ];

  return (

    <div className="stageMonitor">

      <section className="panel">

        <div className="sectionHead">

          <div>
            <div className="eyebrow">
              DISTRIBUTED BOUND
            </div>

            <h2>Controlled by design.</h2>
          </div>

          <button
            className="textButton"
            disabled={loading}
            onClick={() => void refresh()}
          >
            {loading ? "Collecting..." : "Refresh budgets"}
          </button>

        </div>

        <div className="stageMonitorStatus">

          <span className={
            "signal " +
            (data && !error && !stale && !paused
              ? "good"
              : "")
          }>
            <i/>

            {error
              ? "Disconnected"
              : paused
              ? "Paused"
              : stale
              ? "Stale"
              : data
              ? "Live"
              : "Connecting"}

          </span>

          <small>
            {age === null
              ? "Awaiting snapshot"
              : `Updated ${age.toFixed(0)}s ago`}
          </small>

        </div>

        {error && (
          <p className="stageWarning" role="alert">
            {error} Previous data may be stale.
          </p>
        )}

        <div className="stageMetrics">

          {metrics.map(metric => (

            <div
              className="stageMetric"
              key={metric.label}
            >
              <small>{metric.label}</small>
              <strong>{metric.value}</strong>
            </div>

          ))}

        </div>

      </section>

      <section className="panel">

        <div className="sectionHead">

          <div>
            <div className="eyebrow">
              RESOURCE-LOCAL ENFORCEMENT
            </div>

            <h2>Access has limits.</h2>
          </div>

        </div>

        <div className="stageResources">

          {["hr", "payroll", "notification"].map(role => {

            const resource = data?.resources.find(
              item => item.resource === role
            );

            const available =
              resource?.available === true;

            const used = resource?.used ?? 0;

            const limit = resource?.limit ?? 3;

            const exhausted =
              available && used >= limit;

            const percentage = available
              ? Math.min(used / limit, 1)
              : 0;

            const circumference = 2 * Math.PI * 42;

            return (

              <article
                key={role}
                className="stageResource"
              >

                <div className="stageResourceHead">
                  <small>
                    {role.toUpperCase()} · BOUND
                  </small>
                </div>

                <h3>
                  {role === "hr"
                    ? "HR"
                    : role[0].toUpperCase() + role.slice(1)}
                </h3>

                <p>{resource?.action ?? "Awaiting policy"}</p>

                <div className="boundGauge">

                  <svg
                    viewBox="0 0 120 120"
                    role="img"
                    aria-label={
                      available
                        ? `${used} of ${limit} admissions used`
                        : "Budget unavailable"
                    }
                  >

                    <circle
                      cx="60"
                      cy="60"
                      r="42"
                      fill="none"
                      stroke="#dce5df"
                      strokeWidth="8"
                    />

                    <circle
                      className="boundGaugeProgress"
                      cx="60"
                      cy="60"
                      r="42"
                      fill="none"
                      stroke={
                        exhausted ? "#c78682" : "#00a89b"
                      }
                      strokeWidth="8"
                      strokeLinecap="round"
                      strokeDasharray={circumference}
                      strokeDashoffset={
                        circumference * (1 - percentage)
                      }
                      transform="rotate(-90 60 60)"
                    />

                    <text
                      x="60"
                      y="58"
                      textAnchor="middle"
                      className="boundGaugeValue"
                    >
                      {available ? `${used}/${limit}` : "—"}
                    </text>

                    <text
                      x="60"
                      y="73"
                      textAnchor="middle"
                      className="boundGaugeLabel"
                    >
                      Admissions
                    </text>

                  </svg>

                </div>

                <div className={
                  "boundStatus " +
                  (exhausted ? "exhausted" : "")
                }>

                  {available
                    ? exhausted
                      ? "Budget exhausted"
                      : "Capacity available"
                    : "Registry unavailable"}

                </div>

                <div className="stageStateList">

                  <div>
                    <span>Remaining capacity</span>
                    <b>{fmt(resource?.remaining)}</b>
                  </div>

                  <div>
                    <span>Next recovery</span>
                    <b>
                      {resource
                        ? duration(
                            resource.next_recovery_seconds
                          )
                        : "—"}
                    </b>
                  </div>

                  <div>
                    <span>Full recovery</span>
                    <b>
                      {resource
                        ? duration(
                            resource.full_recovery_seconds
                          )
                        : "—"}
                    </b>
                  </div>

                  <div>
                    <span>Lifetime admissions</span>
                    <b>
                      {fmt(resource?.lifetime_admissions)}
                    </b>
                  </div>

                </div>

              </article>

            );

          })}

        </div>

        <p className="fine">
          Recovery estimates reflect the latest snapshot.
          Budget admissions are retained in persistent
          storage after the active window expires.
        </p>

      </section>

      <section className="panel">

        <div className="sectionHead">

          <div>
            <div className="eyebrow">
              POLICY CONFIGURATION
            </div>

            <h2>Persistent restrictions.</h2>
          </div>

        </div>

        <div className="scrollTable">

          <table>

            <tbody>

              <tr>
                <th>Principal</th>
                <td>{data?.policy.principal ?? "—"}</td>
              </tr>

              <tr>
                <th>Limit per resource</th>
                <td>
                  {fmt(data?.policy.limit_per_resource)}
                </td>
              </tr>

              <tr>
                <th>Rolling window</th>
                <td>
                  {fmt(data?.policy.window_seconds)} seconds
                </td>
              </tr>

              <tr>
                <th>Policy type</th>
                <td>{data?.policy.type ?? "—"}</td>
              </tr>

              <tr>
                <th>Collection latency</th>
                <td>
                  {data
                    ? `${data.collection_time_ms.toFixed(3)} ms`
                    : "—"}
                </td>
              </tr>

            </tbody>

          </table>

        </div>

        <p className="fine">
          Read-only monitoring. Independent resource
          capacities are not a global workflow budget.
          Operation quotas do not establish a formal
          privacy guarantee.
        </p>

      </section>

    </div>

  );

}
