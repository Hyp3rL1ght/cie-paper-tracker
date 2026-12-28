import { useEffect, useState } from "react";
import { useServices } from "./Services";
import type { PairInfo, PairRequest, Services } from "./repository";

export function Pairing({ run }: { run: NonNullable<Services["pairing"]> }) {
  const phone = !!useServices().local;
  const [info, setInfo] = useState<PairInfo>({});
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    void run({ action: "inspect" }).then(setInfo, e => setMessage(e.message));
    return () => {
      if (phone) {
        void run({ action: "cancel" }).catch(() => {});
        void run({ action: "cancel-sync" }).catch(() => {});
      }
    };
  }, [phone, run]);
  useEffect(() => {
    if (!info.expires) return;
    const timer = setTimeout(() => {
      setCode("");
      setInfo(i => ({ ...i, match: undefined }));
    }, Math.max(0, info.expires * 1000 - Date.now()));
    return () => clearTimeout(timer);
  }, [info.expires]);

  async function act(action: PairRequest["action"], prompt?: string) {
    if (busy || (prompt && !confirm(prompt))) return;
    setBusy(true);
    setSyncing(action === "sync");
    setMessage("");
    try {
      const { match, candidate, registration } = info;
      const result = await run({ action, match, candidate, registration });
      if (result.replaced) return;
      if (action === "begin" || action === "preview") {
        setInfo({ ...info, ...result });
      } else {
        if (action !== "inspect") setCode(result.code || "");
        setInfo(await run({ action: "inspect" }));
        if (result.message) setMessage(result.message);
        if (action === "check") setMessage("Authenticated connection verified.");
        if (action === "approve") setMessage("Laptop approved. Confirm on Android.");
        if (action === "unpair") setMessage("Revoke the registration on the laptop too.");
      }
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
      setSyncing(false);
    }
  }
  const button = (label: string, action: PairRequest["action"], prompt?: string) =>
    <button onClick={() => void act(action, prompt)}>{label}</button>;
  const digits = info.match?.replace(/^(....)/, "$1 ");
  return <><fieldset className="form" disabled={busy} style={{overflowWrap:"anywhere"}}>
    <p>DEV · {info.endpoint}</p>
    {info.dataset && <p>Dataset {info.dataset}</p>}
    {info.device && <p>Device {info.device}</p>}
    {info.message && <p>{info.message}</p>}
    {code && !digits && <p>Eight-character code · expires in five minutes<br/><code>{code}</code></p>}
    {info.candidate && <p>Requesting device {info.candidate}</p>}
    {digits && <p>Compare on both screens<br/><strong>{digits}</strong></p>}
    {info.preview && <p>{info.preview}</p>}
    <div className="actions">
      {phone ? <>
        {digits ? button("Approve matching identifier", "confirm",
          "Confirm both screens show " + digits + " and the same dataset. Approve on the laptop first.")
          : info.preview ? button("Activate initial snapshot", "activate",
            "Replace the original seed records with this reviewed snapshot? A recovery point will be saved.")
          : <>
            {info.eligible && button(info.dataset ? "Reauthenticate" : "Pair device", "begin")}
            {info.registered && button("Check connection", "check")}
            {info.registered && !info.bootstrap && button("Sync now", "sync")}
            {info.bootstrap && button("Preview initial snapshot", "preview")}
            {button("Unpair locally", "unpair", "Remove local access? Records stay here. Revoke separately on the laptop.")}
          </>}
        {(digits || info.preview) && button("Cancel", "cancel")}
      </> : <>
        {button("Refresh registration", "inspect")}
        {button("Generate code", "issue")}
        {digits && button("Approve enrollment", "approve",
          "Confirm both screens show " + digits + " and the same dataset." +
          (info.registration ? " Replace the current registration when Android confirms?" : ""))}
        {info.expires && button("Reject or cancel", "cancel")}
        {info.registration && button("Revoke device", "revoke", "Revoke access? Offline copies remain on the phone.")}
      </>}
    </div>
    <p role="status">{busy ? "Working…" : message}</p>
  </fieldset>
    {syncing && <button onClick={() => void run({ action: "cancel-sync" })
      .catch(e => setMessage((e as Error).message))}>Cancel sync</button>}
  </>;
}
