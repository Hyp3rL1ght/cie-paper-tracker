export function Sky() {
  return (
    <svg
      className="sky"
      aria-hidden="true"
      viewBox="0 0 510 140"
      preserveAspectRatio="xMaxYMax slice"
    >
      <defs>
        <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse">
          <path d="M0 5L5 0" stroke="var(--sky-stripe)" strokeWidth=".48" />
        </pattern>
        <linearGradient id="mist">
          <stop stopColor="var(--sky-mountain)" />
          <stop offset="1" stopColor="var(--sky-peak)" />
        </linearGradient>
      </defs>
      <g fill="var(--sky-star)">
        {[
          [83, 69],
          [144, 33],
          [211, 26],
          [313, 42],
          [277, 12],
          [358, 74],
          [418, 18],
          [476, 36],
          [182, 69],
          [401, 43],
          [120, 52],
        ].map(([x, y]) => (
          <circle key={x} cx={x} cy={y} r="1.2" />
        ))}
      </g>
      <g fill="var(--sky-star-bright)">
        <path d="M355 15l1.2 4.5 4 1-4 1.2-1.2 4.2-1-4.2-4-1.2 4-1z" />
        <path d="M233 47l1 3 3 .8-3 .8-1 3-1-3-3-.8 3-.8z" />
      </g>
      <circle cx="309" cy="50" r="25" fill="var(--sky-moon)" />
      <circle cx="318" cy="41" r="25" fill="var(--hero-end)" />
      <path
        d="M5 140Q58 120 96 119L167 82l15 4 42-32 21 17 18-12 37 26 21-12 53 28 44-29 55 26 37-30v72"
        fill="url(#mist)"
        stroke="var(--sky-ridge)"
      />
      <path
        d="M60 140l66-26 52 5 41-35 21-7 25-17 39 29 19-12 52 26 47-29 51 27 37-29v68"
        fill="url(#hatch)"
        opacity=".6"
      />
      <path
        d="M0 139q79-24 132-15t105-12q40-19 91-8t98-2l84-19v57"
        fill="var(--sky-hill-back)"
        stroke="var(--sky-hill-edge)"
      />
      <path
        d="M111 140q80-30 158-11t140-13l101-20v44"
        fill="var(--sky-hill-front)"
        stroke="var(--sky-hill-outline)"
      />
      <g fill="var(--sky-trees)">
        {[349, 364, 376, 395, 405, 417, 433, 443, 462, 475, 489, 501].map(
          (x, i) => (
            <path
              key={x}
              transform={
                "translate(" +
                x +
                " " +
                (116 - ((i * 7) % 23)) +
                ") scale(" +
                (0.6 + i / 22) +
                ")"
              }
              d="M0 -33l-5 14 3-1-6 12 4-1-7 11h9v11h4V2h9L4-9l4 1-6-12 3 1z"
            />
          ),
        )}
      </g>
    </svg>
  );
}
export function Cat() {
  return (
    <svg viewBox="0 0 216 125" aria-hidden="true" className="cat">
      <g fill="var(--cat-stars)">
        <path d="M35 23l1.4 4.3 4.4 1.2-4.4 1.3-1.4 4.3-1.3-4.3-4.3-1.3 4.3-1.2z" />
        <circle cx="176" cy="40" r="1" />
        <circle cx="102" cy="16" r="1" />
      </g>
      <path
        d="M0 99q18-20 43-7 27-17 56-3 32-13 57-1 37-18 60-7v44H0"
        fill="var(--cat-hill)"
        stroke="var(--cat-hill-edge)"
      />
      <g
        stroke="var(--cat-outline)"
        strokeWidth="1.8"
        strokeLinejoin="round"
        fill="var(--cat-fill)"
      >
        <path d="M46 94c-5-16 6-35 25-39 17-4 34 0 45 13l13 17c0 13-23 19-48 15" />
        <path d="M100 81q-6-9-2-29l12 10q10-4 20 0l13-10q4 15-1 24 3 17-13 21-19 5-29-8" />
        <path d="M51 79c-13 4-16 19 1 23 19 4 44 0 53-7 6-6-1-11-8-7-13 8-27 9-37 5" />
        <path
          d="M106 79q4 5 8 0m12 0q4 5 8-1m-17 8 3 2 3-3m-3 3q-1 4-5 2m5-2q1 3 4 2m-26-5-10-1m11 5-9 2m49-8 10-2m-10 6 10 1"
          fill="none"
          strokeWidth="1.3"
        />
      </g>
      <g fontFamily="serif" fill="var(--cat-sleep)">
        <text x="147" y="55" fontSize="13">
          z
        </text>
        <text x="158" y="45" fontSize="17">
          z
        </text>
      </g>
    </svg>
  );
}
