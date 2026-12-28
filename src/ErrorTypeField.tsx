import { useState } from "react";
import { errorType, errorTypes } from "./errorTypes";
import { Field, Select, pairs } from "./ui";

export function ErrorTypeField({ category, onChange }: {
  category: string | null;
  onChange: (category: string | null) => void;
}) {
  const [customInput, setCustomInput] = useState<string | null>(null);
  const type = errorType(category);
  const showCustom = customInput !== null || type === "Other";

  return (
    <div className="field">
      <Field label="Error type">
        <Select label="Error type" items={pairs([...errorTypes])}
          value={showCustom ? "Other" : type}
          onChange={value => {
            setCustomInput(null);
            onChange(value === "Unclassified" ? null : value);
          }} />
      </Field>
      {showCustom && (
        <Field label="Custom error type">
          <input type="text" maxLength={120}
            value={customInput ?? (category === "Other" ? "" : category ?? "")}
            onBlur={() => setCustomInput(null)}
            onChange={event => {
              const value = event.target.value;
              setCustomInput(value);
              onChange(value.trim() ? value : "Other");
            }} />
        </Field>
      )}
    </div>
  );
}
