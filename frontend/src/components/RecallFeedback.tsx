import { useState } from "react";
import { apiSend } from "../api";

export function RecallFeedback({ record, onAnswer }: { record: boolean; onAnswer: (yes: boolean) => void }) {
  const [state, setState] = useState<"ready" | "sending" | "closed" | "error">("ready");

  async function answer(useful: boolean) {
    setState("sending");
    try {
      if (record) {
        const { recorded } = await apiSend<{ recorded: boolean }>("POST", "/api/connect/feedback", { useful });
        if (!recorded) {
          setState("closed");
          return;
        }
      }
      onAnswer(useful);
    } catch {
      setState("error");
    }
  }

  if (state === "closed") return <p role="status">Feedback is closed. Refresh to see the latest setup status.</p>;
  return (
    <div role="group" aria-labelledby="recall-question">
      <p id="recall-question">Did the answer match your source and help you?</p>
      <button type="button" disabled={state === "sending"} onClick={() => answer(true)}>Yes</button>{" "}
      <button type="button" disabled={state === "sending"} onClick={() => answer(false)}>No</button>
      {state === "error" && <p role="alert">Couldn’t save your feedback. Please try again.</p>}
    </div>
  );
}
