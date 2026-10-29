import { statusInfo } from "../constants.js";

export default function StatusPill({ status }) {
  const { label, tone } = statusInfo(status);
  return <span className={`pill pill-${tone}`}>{label}</span>;
}
