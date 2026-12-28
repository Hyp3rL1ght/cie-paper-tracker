export const errorTypes = [
  "Unclassified",
  "Conceptual error",
  "Calculation error",
  "Careless mistake",
  "Misread question",
  "Incorrect method",
  "Incomplete explanation",
  "Time management",
  "Knowledge gap",
  "Other",
] as const;

export type ErrorType = typeof errorTypes[number];

export function errorType(category: string | null | undefined): ErrorType {
  if (!category?.trim()) return "Unclassified";
  return errorTypes.find(type => type === category) ?? "Other";
}

export function errorTypeLabel(category: string | null | undefined) {
  const type = errorType(category);
  return type === "Unclassified" ? null
    : type === "Other" && category !== "Other" ? `Other (${category})`
    : type;
}
