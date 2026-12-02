
"use client";

import { useState, useEffect, useRef, useCallback } from "react";

type Resource = {
  resource: string;
  registry_available: boolean;
  issued: number | null;
  ready: number | null;
  processing: number | null;
  completed: number | null;
  expired: number | null;
  unconfirmed: number | null;
  pending_notifications?: number;
};

type StageSnapshot = {
  timestamp: string;
  architecture: string;
  collection_time_ms: number;
  resources: Resource[];
  summary: {
    total_resources: number;
    available_registries: number;
    issued_references: number | null;
    ready_references: number | null;
    completed_stages: number | null;
    processing_stages: number | null;
    expired_references: number | null;
    unconfirmed_stages: number | null;
  };
};

function fmt(value: number | null | undefined) {
  return value ?? "—";
}

const labels: Record<string, string> = {
  hr: "HR",
  payroll: "Payroll",
  notification: "Notification"
};

const descriptions: Record<string, string> = {
  hr: "Eligibility computation",
  payroll: "Protected bonus calculation",
  notification: "Confidential notification preparation"
};

const states = [
  { key: "completed", label: "Completed" },
  { key: "ready", label: "Ready" },
  { key: "processing", label: "Processing" },
  { key: "expired", label: "Expired" },
  { key: "unconfirmed", label: "Unconfirmed" }
] as const;

export default function StageMonitor({
  active,
  paused
}: {
  active: boolean;
  paused: boolean;
}) {
  const [data, setData] = useState<StageSnapshot | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [now, setNow] = useState(Date.now());

  const busy = useRef(false);

  const refresh = useCallback(async () => {
    if (busy.current) return;

    busy.current = true;
    setLoading(true);

    try {
      const response = await fetch("/api/stages", {
        cache: "no-store",
        signal: AbortSignal.timeout(18000)
      });

      if (!response.ok) {
        throw new Error("Stage monitor unavailable");
      }

      const result = await response.json();

      setData(result);
      setError("");
      setNow(Date.now());

    } catch {
      setError("Unable to retrieve stage telemetry.");

    } finally {
      busy.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!active) return;

    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => clearInterval(timer);
  }, [active]);

  useEffect(() => {
    if (!active || paused) return;

    void refresh();

    const timer = setInterval(() => {
      void refresh();
    }, 5000);

    return () => clearInterval(timer);

  }, [active, paused, refresh]);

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
      label: "Available registries",
      value: summary
        ? `${summary.available_registries}/${summary.total_resources}`
        : "—"
    },
    {
      label: "Issued references",
      value: fmt(summary?.issued_references)
    },
    {
      label: "Completed stages",
      value: fmt(summary?.completed_stages)
    },
    {
      label: "Ready references",
      value: fmt(summary?.ready_references)
    },
    {
      label: "Processing stages",
      value: fmt(summary?.processing_stages)
    },
    {
      label: "Expired references",
      value: fmt(summary?.expired_references)
    }
  ];

  return (
    <div className="stageMonitor">

      <section className="panel">

        <div className="sectionHead">
          <div>
            <div className="eyebrow">
              DISTRIBUTED FLUX
            </div>
            <h2>Independent by design.</h2>
          </div>

          <button
            className="textButton"
            disabled={loading}
            onClick={() => void refresh()}
          >
            {loading ? "Collecting..." : "Refresh stages"}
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
          <p role="alert" className="stageWarning">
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
              RESOURCE REGISTRIES
            </div>
            <h2>References in motion.</h2>
          </div>
        </div>

        <div className="stageResources">

          {["hr", "payroll", "notification"].map(role => {
            const resource = data?.resources.find(
              item => item.resource === role
            );

            const available =
              resource?.registry_available === true;

            return (
              <article
                className="stageResource"
                key={role}
              >

                <div className="stageResourceHead">
                  <small>
                    {role.toUpperCase()} · RESOURCE
                  </small>

                  <span className={
                    "signal " + (available ? "good" : "")
                  }>
                    <i/>
                    {available
                      ? "Available"
                      : "Unavailable"}
                  </span>
                </div>

                <h3>{labels[role]}</h3>

                <p>{descriptions[role]}</p>

                <div className="stageIssued">
                  <span>Issued references</span>
                  <strong>
                    {available
                      ? fmt(resource?.issued)
                      : "—"}
                  </strong>
                </div>

                <div
                  className="stageDistribution"
                  aria-label="Reference status distribution"
                >
                  {available &&
                    resource &&
                    (resource.issued ?? 0) > 0 &&
                    states.map(state => (
                      <div
                        key={state.key}
                        className={
                          "stageSegment " + state.key
                        }
                        style={{
                          width: `${
                            ((resource[state.key] ?? 0)
                            / (resource.issued ?? 1))
                            * 100
                          }%`
                        }}
                        title={
                          `${state.label}: ${
                            resource[state.key]
                          }`
                        }
                      />
                    ))
                  }
                </div>

                <div className="stageStateList">
                  {states.map(state => (
                    <div key={state.key}>
                      <span>
                        <i className={
                          "stageDot " + state.key
                        }/>
                        {state.label}
                      </span>
                      <b>
                        {available
                          ? fmt(resource?.[state.key])
                          : "—"}
                      </b>
                    </div>
                  ))}
                </div>

                {role === "notification" && (
                  <div className="stagePending">
                    Pending notifications
                    <b>
                      {available
                        ? fmt(resource?.pending_notifications)
                        : "—"}
                    </b>
                  </div>
                )}

              </article>
            );
          })}

        </div>

        <p className="fine">
          Registry availability does not indicate container
          liveness. Status counts describe individual
          resource stages, not globally completed workflows.
        </p>

      </section>

      <section className="panel">

        <div className="sectionHead">
          <div>
            <div className="eyebrow">
              COLLECTION OBSERVATIONS
            </div>
            <h2>Measured, not assumed.</h2>
          </div>
        </div>

        <div className="stageCollection">

          <div>
            <small>Collection latency</small>
            <strong>
              {data
                ? `${data.collection_time_ms.toFixed(3)} ms`
                : "—"}
            </strong>
          </div>

          <div>
            <small>Unconfirmed stages</small>
            <strong>
              {fmt(summary?.unconfirmed_stages)}
            </strong>
          </div>

          <div>
            <small>Last snapshot</small>
            <strong>
              {data
                ? new Date(data.timestamp).toLocaleTimeString()
                : "—"}
            </strong>
          </div>

        </div>

        <p className="fine">
          Aggregate metadata only. No employee records,
          reference tokens or protected payloads are displayed.
        </p>

      </section>

    </div>
  );
}
