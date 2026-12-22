const paths: Record<string, string> = {
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 7 0 0 1 16 0",
  chat: "M20 11a8 8 0 0 1-8 8H8l-5 3 1.5-6A8 8 0 1 1 20 11ZM8 10h8m-8 4h5",
  plus: "M12 5v14M5 12h14",
  matters: "M3 8V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v1M3 8v10a2 2 0 0 0 2 2h14l3-10H7L4 19",
  scenes: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  laws: "M17 17l5 5M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0ZM7 9h7M7 12h5",
  cases: "M12 6C8 3 5 4 2 4v14c4-1 7 0 10 2 3-2 6-3 10-2V4c-3 0-6-1-10 2Zm0 0v14",
  templates: "M5 2h10l4 4v16H5zM14 2v5h5M8 11h8m-8 4h8m-8 4h5",
  calculators: "M5 2h14v20H5zM8 6h8v3H8zm0 7v.1m4-.1v.1m4-.1v.1M8 17v.1m4-.1v.1m4-.1v.1",
  publish: "M7 20H2v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v2H7Zm5-13a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM16 4a4 4 0 0 1 0 7m1 3a5 5 0 0 1 5 5v1h-4",
  "my-leads": "M2 5h20v14H2zM2 5l10 8L22 5",
  apply: "M12 2 3 6v5c0 5 5 9 9 11 4-2 9-6 9-11V6ZM8 12l3 3 5-6",
  send: "M5 12h14m-6-6 6 6-6 6",
  insert: "M6 18 18 6M8 6h10v10",
  labor: "M2 7h20v13H2zM8 7V4h8v3M2 11l9 2h2l9-2M11 12v3h2v-3",
  rent: "M2 11 12 3l10 8M5 9v12h14V9m-9 12v-7h4v7",
  loan: "M5 3h14v18l-4-2-3 2-3-2-4 2zM9 7l3 4 3-4m-6 5h6m-6 3h6m-3-4v6",
  shopping: "M4 8h16l1 13H3ZM8 10V6a4 4 0 0 1 8 0v4",
  menu: "M3 6h18M3 12h18M3 18h18",
  scales: "M12 3v17M7 21h10M3 7l9-2 9 2M5 7l-4 8h8L5 7Zm14 0-4 8h8l-4-8ZM1 15q4 5 8 0m6 0q4 5 8 0",
};

export function ConsultIcon({ name, size = 18 }: { name: string; size?: number }) {
  return <svg className="consult-icon" aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>;
}

export function ConsultIllustration() {
  return (
    <svg className="consult-illustration" aria-hidden="true" viewBox="0 0 240 132" fill="none">
      <circle cx="131" cy="76" r="53" fill="#deefec" />
      <path d="M41 112a87 87 0 1 1 174 0" stroke="#a3c8c6" strokeDasharray="2 5" />
      <g stroke="#33777a" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round">
        <path d="M32 122h175m6 0h15M4 122h20" opacity=".55" />
        <path d="M126 36V19l18 5-18 4" fill="#3f8b87" />
        <path d="M53 66l73-33 73 33z" fill="white" />
        <path d="M70 63l56-25 56 25" />
        <path d="M57 66h138v6H57zM55 113h142v5H55zm-6 5h154v4H49z" fill="#fff" />
        {[66, 89, 112, 135, 158, 181].map((x) => (
          <g key={x} transform={`translate(${x},72)`}>
            <path d="M-5 0h12v4H-5zM-3 4h8v33h-8zM-5 37h12v4H-5z" fill="white" />
            <path d="M2 5v31" stroke="#9cbfbc" />
          </g>
        ))}
        <circle cx="126" cy="54" r="8" fill="#edf7f7" />
        <path d="M122 54l3 3 5-6" />
        <path d="M47 115C45 94 39 79 28 76c-2 15 3 28 19 39ZM47 115c-12-20-26-19-31-18 6 15 17 20 31 18ZM47 115c-4-12-1-24 7-30 3 13 0 23-7 30Z" fill="#c4ded8" />
        <path d="M203 116q-4-25 15-34 2 21-15 34ZM203 116q10-17 25-14-8 16-25 14Z" fill="#c4ded8" />
      </g>
    </svg>
  );
}
