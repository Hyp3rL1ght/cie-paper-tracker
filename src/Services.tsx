import { createContext, useContext } from "react";
import type { Services } from "./repository";

export const ServiceContext = createContext<Services | null>(null);

export function useServices() {
  const services = useContext(ServiceContext);
  if (!services) throw Error("Workspace services unavailable");
  return services;
}
