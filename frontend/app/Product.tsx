// Simple line drawings of the made-up shop's products.
const drawings: [string, string][] = [
  ["lamp", "M17 8h14l5 13H12zM24 21v15M16 38c0-2 3-3 8-3s8 1 8 3z"],
  ["cushion", "M11 13c5 2 21 2 26 0-2 6-2 16 0 22-5-2-21-2-26 0 2-6 2-16 0-22zM24 22v4M22 24h4"],
  ["tray", "M7 20h34l-4 13H11zM7 20c-3 0-3-5 1-5h4M41 20c3 0 3-5-1-5h-4M13 27h22"],
  ["clock", "M24 9a15 15 0 1 0 0 30 15 15 0 0 0 0-30zM24 15v9l6 4"],
  ["bottle", "M20 7h8v5h-8zM20 12c0 4-4 4-4 9v18h16V21c0-5-4-5-4-9M16 26h16"],
  ["frame", "M10 9h28v30H10zM15 14h18v20H15zM15 30l6-7 5 5 3-3 4 5"],
  ["bookshelf", "M11 7h26v33H11zM11 18h26M11 29h26M16 11v7M20 11v7M31 22v7M27 22v7M16 33v7"],
  ["organiser", "M9 21h30v17H9zM19 21v17M29 21v17M13 21V11M24 21V9M34 21v-7"],
];

export function Product({ name }: { name: string }) {
  const path = drawings.find(([word]) => name.toLowerCase().includes(word))?.[1] ?? "M10 16l14-7 14 7v16l-14 7-14-7zM10 16l14 7 14-7M24 23v16";
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round">
      <path d={path} />
    </svg>
  );
}
