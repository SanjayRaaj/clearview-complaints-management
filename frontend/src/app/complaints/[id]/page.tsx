"use client";

import {
  Button,
  Checkbox,
  InlineNotification,
  Modal,
  NumberInput,
  Tag,
  TextArea,
  TextInput,
} from "@carbon/react";
import { use, useState, type ReactNode } from "react";

import { ErrorNote, FlagTags, Loading, ReasonTags, StatusTag } from "@/components/common";
import { ApiError, api, useLoad, type ComplaintDetail, type ReviewView } from "@/lib/api";
import { canApprove, gbp, parseAmount, pct, reasonLabel, reasonValid, when } from "@/lib/format";

type Pathway = "request_retriage" | "escalate_investigations";

export default function CasePage({ params }: { params: Promise<{ id: string }> }): ReactNode {
  const { id } = use(params);
  const valid = /^CMP-\d{4}$/.test(id);
  const detail = useLoad(() => (valid ? api<ComplaintDetail>("GET", `/complaints/${id}`) : Promise.reject(new ApiError(404, "Not found"))), [id]);
  const review = useLoad(() => (valid ? api<ReviewView>("GET", `/cases/${id}/review`) : Promise.reject(new ApiError(404, "Not found"))), [id]);
  const [notice, setNotice] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [pipelineRunning, setPipelineRunning] = useState(false);

  function refresh(): void {
    detail.reload();
    review.reload();
  }
  async function act(fn: () => Promise<unknown>, ok: string): Promise<boolean> {
    setNotice(null);
    try {
      await fn();
      setNotice({ kind: "success", text: ok });
      refresh();
      return true;
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? friendly(e) : "Request failed" });
      return false;
    }
  }

  async function runPipeline(): Promise<void> {
    setPipelineRunning(true);
    try {
      await act(
        () => api("POST", `/complaints/${id}/runs`),
        "Four-agent run completed. Check the updated status and review reasons.",
      );
    } finally {
      setPipelineRunning(false);
    }
  }

  const v = review.data;
  const d = v?.draft ?? null;
  const open = v?.status === "PendingHumanReview";

  return (
    <div className="page">
      <h1>
        {id} {v ? <StatusTag status={v.status} /> : null}
      </h1>
      <ErrorNote message={detail.error ?? review.error} />
      <Loading loading={(detail.loading || review.loading) && !v} />
      {notice ? (
        <InlineNotification
          kind={notice.kind}
          title={notice.kind === "success" ? "Done" : "Not done"}
          subtitle={notice.text}
          onCloseButtonClick={() => setNotice(null)}
          lowContrast
        />
      ) : null}

      {detail.data && v ? (
        <div className="two-col">
          <div className="stack">
            <section className="panel" aria-labelledby="c-h">
              <h2 id="c-h">Complaint</h2>
              <p className="tile-note">
                {detail.data.channel} · received {when(detail.data.received_at)} · {detail.data.category ?? "not yet triaged"} · priority {detail.data.priority ?? "n/a"}
              </p>
              <p className="complaint-text">{detail.data.complaint_text}</p>
              <FlagTags
                vulnerable={detail.data.flag_vulnerable}
                legal={detail.data.flag_legal_threat}
                deadline={detail.data.flag_fca_deadline_lt_48h}
                vulnerability={detail.data.vulnerability_status}
              />
              {detail.data.status === "Received" ? (
                <div className="row">
                  <Button size="sm" disabled={pipelineRunning} onClick={() => void runPipeline()}>
                    {pipelineRunning ? "Running four-agent pipeline…" : "Run four-agent pipeline"}
                  </Button>
                </div>
              ) : null}
            </section>

            {d ? (
              <section className="panel" aria-labelledby="l-h">
                <h2 id="l-h">Draft response letter</h2>
                <LetterEditor
                  key={d.letter.versions.length}
                  id={id}
                  versions={d.letter.versions}
                  tone={d.letter.tone}
                  editable={open}
                  onSave={(body) => act(() => api("PUT", `/cases/${id}/letter`, { body }), "Letter saved as a new version.")}
                />
              </section>
            ) : (
              <p>No draft yet. The pipeline has not completed for this complaint.</p>
            )}

            <section className="panel" aria-labelledby="h-h">
              <h2 id="h-h">History</h2>
              {v.decisions.length === 0 && !v.dispatch ? <p>No decisions recorded.</p> : null}
              <ul>
                {v.decisions.map((x) => (
                  <li key={x.decision_id}>
                    {when(x.decided_at)}: {x.pathway.replaceAll("_", " ")} by {x.reviewer_role}
                  </li>
                ))}
                {v.dispatch ? (
                  <li>
                    {when(v.dispatch.dispatched_at)}: dispatch {v.dispatch.status}
                    {v.dispatch.notification_ref ? ` (${v.dispatch.notification_ref})` : ""}, attempt {v.dispatch.attempt_no}
                  </li>
                ) : null}
              </ul>
            </section>
          </div>

          <div className="stack">
            {d ? (
              <HumanValidation
                view={v}
                id={id}
                open={open}
                onAck={(reasons) => act(() => api("POST", `/cases/${id}/acknowledge-reasons`, { reasons }), "Reasons acknowledged.")}
                onOverride={(amount, justification) =>
                  act(() => api("POST", `/cases/${id}/redress-override`, { amount_gbp: amount, justification }), "Redress override recorded.")
                }
                onApprove={() => act(() => api("POST", `/cases/${id}/decision`, { pathway: "approve_dispatch" }), "Approved. The decision and dispatch are recorded.")}
                onReason={(pathway, reason) =>
                  act(
                    () => api("POST", `/cases/${id}/decision`, { pathway, reason }),
                    pathway === "request_retriage" ? "Recommendation rejected: the case was re-run." : "Escalated to Investigations.",
                  )
                }
              />
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function friendly(e: ApiError): string {
  if (e.status === 403) return "Your role cannot do this. Supervisor is read-only.";
  if (e.status === 409) return "The case is not in a state that allows this action. Refresh and check its status.";
  if (e.status === 422) return "The input was not accepted. Check the required fields.";
  if (e.status === 502 || e.status === 503) return "The dispatch service did not complete. Nothing was sent; you may retry.";
  return e.message;
}

function LetterEditor({
  versions,
  tone,
  editable,
  onSave,
}: {
  id: string;
  versions: { version_no: number; body: string; author_role: string; created_at: string }[];
  tone: string;
  editable: boolean;
  onSave: (body: string) => Promise<boolean>;
}): ReactNode {
  const latest = versions[versions.length - 1];
  const [text, setText] = useState(latest?.body ?? "");
  const changed = text !== (latest?.body ?? "");
  return (
    <div className="stack">
      <p className="tile-note">
        Tone: {tone}. Version {latest?.version_no ?? 0} by {latest?.author_role ?? "n/a"}. Plain text only: markup is not rendered.
      </p>
      {editable ? (
        <>
          <TextArea id="letter" labelText="Letter text" rows={10} maxCount={20000} value={text} onChange={(e) => setText(e.target.value)} />
          <Button size="sm" disabled={!changed || text.trim().length === 0} onClick={() => void onSave(text)}>
            Save as new version
          </Button>
        </>
      ) : (
        <div className="letter">{latest?.body ?? ""}</div>
      )}
    </div>
  );
}

function HumanValidation(props: {
  view: ReviewView;
  id: string;
  open: boolean;
  onAck: (reasons: string[]) => Promise<boolean>;
  onOverride: (amount: number, justification: string) => Promise<boolean>;
  onApprove: () => Promise<boolean>;
  onReason: (pathway: Pathway, reason: string) => Promise<boolean>;
}): ReactNode {
  const { view, open } = props;
  const d = view.draft;
  const [picked, setPicked] = useState<string[]>([]);
  const [amountText, setAmountText] = useState("");
  const [justification, setJustification] = useState("");
  const [modal, setModal] = useState<Pathway | null>(null);
  const [reason, setReason] = useState("");
  if (!d) return null;

  const amount = parseAmount(amountText);
  const overrideOk = amount !== null && justification.trim().length > 0 && justification.length <= 500;
  const approvable = canApprove(d.unacknowledged_reasons, view.status);

  return (
    <section className="panel" aria-labelledby="hv-h">
      <h2 id="hv-h">Human validation</h2>
      <div className="stack">
        <div>
          <strong>Why this needs review</strong>
          <div>
            <ReasonTags reasons={d.review_reasons} />
          </div>
        </div>
        <div className="tile-note">
          STP: {d.stp.eligible ? "eligible" : "not eligible"} (confidence {pct(d.stp.confidence)}, threshold {pct(d.stp.threshold)}, DEMO scale). Nothing is dispatched automatically.
        </div>
        <div>
          <strong>Redress</strong>
          <div>
            Proposed {gbp(d.proposed_redress_gbp)} · effective {gbp(d.effective_redress_gbp)}
          </div>
          <div className="tile-note">
            Approval band and required authority are not determined in this demo. The £150 review trigger is a separate control from any authority limit.
          </div>
        </div>

        {d.unacknowledged_reasons.length > 0 ? (
          <fieldset style={{ border: "none", padding: 0 }} disabled={!open}>
            <legend>Acknowledge each reason before approving</legend>
            {d.unacknowledged_reasons.map((r) => (
              <Checkbox
                key={r}
                id={`ack-${r}`}
                labelText={reasonLabel(r)}
                checked={picked.includes(r)}
                onChange={(_: unknown, { checked }: { checked: boolean }) =>
                  setPicked((p) => (checked ? [...p, r] : p.filter((x) => x !== r)))
                }
              />
            ))}
            <Button
              size="sm"
              kind="secondary"
              disabled={!open || picked.length === 0}
              onClick={() => void props.onAck(picked).then((ok) => ok && setPicked([]))}
            >
              Acknowledge selected
            </Button>
          </fieldset>
        ) : (
          <Tag type="green" size="sm">All reasons acknowledged</Tag>
        )}

        {d.overrides.length > 0 ? (
          <div className="tile-note">
            Overrides: {d.overrides.map((o) => `${gbp(o.amount_before_gbp)} to ${gbp(o.amount_after_gbp)} (${o.reviewer_role}: ${o.justification})`).join("; ")}
          </div>
        ) : null}

        <fieldset style={{ border: "none", padding: 0 }} disabled={!open}>
          <legend>Override redress</legend>
          <NumberInput
            id="amount"
            label="New amount (£)"
            hideSteppers
            allowEmpty
            min={0}
            max={1000000}
            step={0.01}
            value={amountText}
            invalid={amountText !== "" && amount === null}
            invalidText="Enter an amount up to £1,000,000 with at most two decimals."
            onChange={(_: unknown, state: { value: string | number }) => setAmountText(String(state.value ?? ""))}
          />
          <TextArea
            id="justification"
            labelText="Justification (required)"
            rows={2}
            maxCount={500}
            value={justification}
            onChange={(e) => setJustification(e.target.value)}
          />
          <Button
            size="sm"
            kind="secondary"
            disabled={!open || !overrideOk}
            onClick={() =>
              amount !== null &&
              void props.onOverride(amount, justification.trim()).then((ok) => {
                if (ok) {
                  setAmountText("");
                  setJustification("");
                }
              })
            }
          >
            Record override
          </Button>
        </fieldset>

        <div className="row" style={{ marginBottom: 0 }}>
          <Button disabled={!approvable} onClick={() => void props.onApprove()}>
            Approve and dispatch
          </Button>
          <Button kind="secondary" disabled={!open} onClick={() => setModal("request_retriage")}>
            Reject recommendation
          </Button>
          <Button kind="danger--tertiary" disabled={!open} onClick={() => setModal("escalate_investigations")}>
            Escalate to Investigations
          </Button>
        </div>
        {!open ? <p className="tile-note">This case is {view.status}; decisions are only available while it is PendingHumanReview.</p> : null}
        {open && !approvable ? <p className="tile-note">Approve is enabled once every reason above is acknowledged.</p> : null}
      </div>

      <Modal
        open={modal !== null}
        modalHeading={modal === "request_retriage" ? "Reject recommendation" : "Escalate to Investigations"}
        modalLabel={view.complaint_id}
        primaryButtonText={modal === "request_retriage" ? "Reject and re-run" : "Escalate"}
        secondaryButtonText="Cancel"
        primaryButtonDisabled={!reasonValid(reason)}
        danger={modal === "escalate_investigations"}
        onRequestClose={() => setModal(null)}
        onRequestSubmit={() => {
          if (modal && reasonValid(reason)) {
            void props.onReason(modal, reason.trim()).then(() => {
              setModal(null);
              setReason("");
            });
          }
        }}
      >
        <p className="tile-note" style={{ marginBottom: "1rem" }}>
          {modal === "request_retriage"
            ? "Rejecting submits a re-triage request: the four agents run again as a new attempt and the earlier attempt stays on record."
            : "Escalation is terminal in this demo."}
        </p>
        <TextInput
          id="reason"
          labelText="Reason (required, up to 500 characters)"
          value={reason}
          maxLength={500}
          invalid={reason.length > 0 && !reasonValid(reason)}
          invalidText="A reason is required."
          onChange={(e) => setReason(e.target.value)}
        />
      </Modal>
    </section>
  );
}
