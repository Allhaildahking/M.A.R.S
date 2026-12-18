import type { ReactNode, SVGProps } from "react";

export type IconName =
  | "plus" | "clock" | "trash" | "menu" | "sun" | "moon"
  | "arrow-up" | "arrow-up-right" | "mic" | "stop"
  | "volume" | "pause" | "x";

type Props = SVGProps<SVGSVGElement> & { name: IconName };

const artwork: Record<IconName, ReactNode> = {
  plus: <path d="M12 5v14M5 12h14" />,
  clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3.5 2" /></>,
  trash: <><path d="M4 7h16M9 7V4.5h6V7M7 7l.8 13h8.4L17 7M10 11v5M14 11v5" /></>,
  menu: <><path d="M4 7h16M4 12h16M4 17h16" /></>,
  sun: <><circle cx="12" cy="12" r="3.5" /><path d="M12 2.5v2M12 19.5v2M4.8 4.8l1.4 1.4M17.8 17.8l1.4 1.4M2.5 12h2M19.5 12h2M4.8 19.2l1.4-1.4M17.8 6.2l1.4-1.4" /></>,
  moon: <path d="M19.5 15.3A8.2 8.2 0 0 1 8.7 4.5 8.4 8.4 0 1 0 19.5 15.3Z" />,
  "arrow-up": <><path d="M12 19V5M6 11l6-6 6 6" /></>,
  "arrow-up-right": <><path d="M7 17 17 7M8 7h9v9" /></>,
  mic: <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M9 21h6" /></>,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />,
  volume: <><path d="M4 10v4h3l5 4V6l-5 4H4Z" /><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11" /></>,
  pause: <><path d="M8 6v12M16 6v12" /></>,
  x: <><path d="m6 6 12 12M18 6 6 18" /></>,
};

export default function Icon({ name, className, ...props }: Props) {
  return (
    <svg
      className={["icon", className].filter(Boolean).join(" ")}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {artwork[name]}
    </svg>
  );
}
