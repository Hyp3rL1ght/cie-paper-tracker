import { useId, useSyncExternalStore } from "react";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import type { AppearanceMode } from "./repository";
import { useServices } from "./Services";
import "./appearance.css";

const options = [
  { value: "light", label: "Light", Icon: Sun, description: "Soft, bright surfaces for well-lit spaces." },
  { value: "dark", label: "Dark", Icon: Moon, description: "Midnight surfaces for low-light study." },
  { value: "system", label: "System", Icon: Monitor, description: "Follow your device’s appearance." },
] as const;
const changeEvent = "cie:appearance";
const initial = document.documentElement.dataset.appearance;
let selected: { mode: AppearanceMode; error: string } = {
  mode: initial === "light" || initial === "system" ? initial : "dark",
  error: "",
};
let pending = Promise.resolve();
const notify = () => window.dispatchEvent(new Event(changeEvent));

function subscribe(render: () => void) {
  window.addEventListener(changeEvent, render);
  return () => window.removeEventListener(changeEvent, render);
}

function select(mode: AppearanceMode, save: (mode: AppearanceMode) => Promise<void>) {
  document.documentElement.dataset.appearance = mode;
  const change = { mode, error: "" };
  selected = change;
  notify();
  pending = pending.then(() => save(mode)).catch((error: Error) => {
    if (selected !== change) return;
    selected = { mode, error: error.message };
    notify();
  });
}

function Preview({ mode }: { mode: AppearanceMode }) {
  const layout = <><i /><span><b /><b /><b /></span></>;
  return (
    <span className="appearancePreview" aria-hidden="true">
      <span className="previewLayout" data-preview={mode === "dark" ? "dark" : "light"}>{layout}</span>
      {mode === "system" && <span className="previewLayout previewSplit" data-preview="dark">{layout}</span>}
    </span>
  );
}

export function AppearanceChoices({ disabled = false }: { disabled?: boolean }) {
  const { saveAppearance } = useServices();
  const { mode, error } = useSyncExternalStore(subscribe, () => selected);
  const group = useId();
  return <>
    <fieldset className="appearanceChoices" disabled={disabled}>
      <legend className="sr-only">Appearance mode</legend>
      {options.map(({ value, label, Icon, description }) => (
        <label className="appearanceCard" key={value}>
          <input className="sr-only" type="radio" name={group} value={value}
            checked={mode === value} onChange={() => { if (saveAppearance) select(value, saveAppearance); }}
            aria-label={label} aria-describedby={`${group}-${value}`} />
          <Preview mode={value} />
          <span className="appearanceCardTitle">
            <Icon size={19} aria-hidden="true" /> {label}
            <span className="appearanceIndicator" aria-hidden="true">{mode === value && <Check size={12} />}</span>
          </span>
          <small id={`${group}-${value}`}>{description}</small>
        </label>
      ))}
    </fieldset>
    {error && saveAppearance && <div className="error" role="alert">
      {error}
      <button type="button" onClick={() => select(mode, saveAppearance)}>Retry saving</button>
    </div>}
  </>;
}
