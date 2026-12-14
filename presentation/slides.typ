// fraud-mlops final presentation (issue #33)
// compile: typst compile presentation/slides.typ presentation/slides.pdf

#let ink = rgb("#1E242B")
#let heading-gray = rgb("#3A4451")
#let muted = rgb("#64707D")
#let line-gray = rgb("#E2E6EC")
#let track-gray = rgb("#ECEEF2")
#let soft-bg = rgb("#F7F8FA")
#let accent = rgb("#B91C1C")
#let wait-bg = rgb("#FDE8E8")
#let train-bar = rgb("#2C3540")
#let check-bar = rgb("#8B95A5")

#set page(
  width: 25.4cm,
  height: 14.29cm,
  margin: (top: 1.35cm, bottom: 1.25cm, left: 1.85cm, right: 1.85cm),
  fill: white,
  foreground: context {
    let cur = counter(page).get().first()
    let total = counter(page).final().first()
    let ratio = cur / total
    place(
      bottom + left,
      rect(width: 100%, height: 2.8pt, fill: track-gray, stroke: none),
    )
    place(
      bottom + left,
      rect(width: 100% * ratio, height: 2.8pt, fill: accent, stroke: none),
    )
    if cur > 1 {
      place(
        bottom + right,
        dx: -1.85cm,
        dy: -0.42cm,
        text(size: 10pt, fill: muted, weight: "regular")[#cur / #total],
      )
    }
  },
)

#set text(
  font: ("Noto Sans", "Ubuntu Sans"),
  size: 14.5pt,
  fill: ink,
)
#set par(leading: 0.72em, spacing: 0.8em, justify: false)
#set list(
  spacing: 1.45em,
  body-indent: 0.75em,
  marker: text(fill: accent)[–],
)

#show raw: set text(font: ("Noto Sans Mono", "Ubuntu Sans Mono"), size: 0.9em)

#let slide-title(kicker, title, gap: 0.7cm) = {
  text(size: 9.5pt, fill: accent, tracking: 0.08em, weight: "medium")[#kicker]
  v(0.16cm)
  text(size: 20.5pt, weight: "semibold", fill: ink)[#title]
  v(gap)
}

// ---------------------------------------------------------------------------
// Slide 1 · Title
// ---------------------------------------------------------------------------
#v(1fr)
#text(size: 9.5pt, fill: accent, tracking: 0.08em, weight: "medium")[
  MLOPS FINAL PROJECT - CONTINUOUS LEARNING IN FRAUD DETECTION
]
#v(0.45cm)
#par(leading: 0.42em)[
  #text(size: 29pt, weight: "semibold", fill: ink)[
    Keeping a Fraud Detector \ Accurate Over Time
  ]
]
#v(0.45cm)
#text(size: 16.5pt, fill: muted)[
  Can we retrain only when needed and still catch the same frauds?
]
#v(0.32cm)
#text(size: 14pt, fill: muted)[
  Metric: Recall\@100 (share of all frauds caught in 100 daily alerts)
]
#v(1.35cm)
#line(length: 100%, stroke: 0.5pt + line-gray)
#v(0.45cm)
#text(size: 14pt, fill: ink)[
  Némo Mantero - Arlind Baftiju - Sherazade Ligali - Nicolas Rivier
]
#v(0.16cm)
#text(size: 13pt, fill: muted)[
  14 December 2026
]
#v(1.1fr)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 2 · The Constraint (Top bullets + Bottom borderless timeline)
// ---------------------------------------------------------------------------
#slide-title([01 - THE CONSTRAINT], [Why a 7-Day Label Delay Changes Everything], gap: 0.65cm)

- On day #emph[t], we score every payment and send 100 alerts.
- Confirmed fraud results arrive 7 days later, up to day #emph[t] - 7.
- We never train on the 7 waiting days, avoiding future labels.

#v(1.15cm)

#text(size: 9.5pt, fill: muted, tracking: 0.08em)[
  DATA WINDOW AVAILABLE ON DAY #emph[t]
]
#v(0.35cm)

// proportional horizontal bars: 28d train, 7d check, 7d waiting
#grid(
  columns: (28fr, 7fr, 7fr),
  gutter: 3pt,
  rect(
    width: 100%,
    height: 1.75cm,
    fill: train-bar,
    stroke: none,
    radius: (left: 4pt),
    align(center + horizon)[
      #text(size: 13.5pt, weight: "semibold", fill: white)[28d Train]
      #v(0.12em)
      #text(size: 11pt, fill: rgb("#CBD5E1"))[Confirmed fraud labels]
    ],
  ),
  rect(
    width: 100%,
    height: 1.75cm,
    fill: check-bar,
    stroke: none,
    align(center + horizon)[
      #text(size: 13pt, weight: "semibold", fill: white)[7d Check]
      #v(0.12em)
      #text(size: 10.5pt, fill: rgb("#F1F5F9"))[Recall\@100]
    ],
  ),
  rect(
    width: 100%,
    height: 1.75cm,
    fill: wait-bg,
    stroke: none,
    radius: (right: 4pt),
    align(center + horizon)[
      #text(size: 12.5pt, weight: "semibold", fill: accent)[7d Waiting]
      #v(0.12em)
      #text(size: 10.5pt, fill: accent)[Do not use]
    ],
  ),
)

#v(0.22cm)

// milestone dates aligned to bar transitions (28/42 = 66.67%, 35/42 = 83.33%)
#box(width: 100%, height: 1.15cm)[
  #place(top + left, dx: 0%)[
    #line(start: (0pt, 0pt), end: (0pt, 5pt), stroke: 0.8pt + line-gray)
    #v(0.12cm)
    #text(size: 12pt, fill: muted)[#emph[t] - 41]
  ]
  #place(top + left, dx: 66.67% - 1.2cm)[
    #box(width: 2.4cm, align(center)[
      #line(start: (0pt, 0pt), end: (0pt, 5pt), stroke: 0.8pt + line-gray)
      #v(0.12cm)
      #text(size: 12pt, fill: muted)[#emph[t] - 14]
    ])
  ]
  #place(top + left, dx: 83.33% - 1.2cm)[
    #box(width: 2.4cm, align(center)[
      #line(start: (0pt, 0pt), end: (0pt, 5pt), stroke: 0.9pt + accent)
      #v(0.12cm)
      #text(size: 12pt, weight: "semibold", fill: accent)[#emph[t] - 7]
    ])
  ]
  #place(top + right, dx: 0%)[
    #align(right)[
      #line(start: (0pt, 0pt), end: (0pt, 5pt), stroke: 0.8pt + ink)
      #v(0.12cm)
      #text(size: 12pt, weight: "semibold", fill: ink)[Today #emph[t]]
    ]
  ]
]

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 3 · Adaptation (Borderless vertical stepper LEFT, 3 editorial blocks RIGHT)
// ---------------------------------------------------------------------------
#slide-title([02 - ADAPTATION], [Two Ways to Adapt: Update History vs. Retrain], gap: 0.55cm)

#let stepper-item(num, title, detail, connector: 0.95cm, last: false) = {
  grid(
    columns: (1.05cm, 1fr),
    gutter: 0.3cm,
    align: top,
    [
      #align(center)[
        #text(size: 14pt, weight: "semibold", fill: accent)[#num]
        #if not last [
          #v(0.18cm)
          #line(start: (0pt, 0pt), end: (0pt, connector), stroke: 0.9pt + line-gray)
        ]
      ]
    ],
    [
      #stack(
        dir: ttb,
        spacing: 0.14cm,
        text(size: 13.5pt, weight: "semibold", fill: ink)[#title],
        text(size: 12.5pt, fill: muted)[→ #detail],
      )
    ],
  )
}

#let editorial-block(title, body, title-color: accent) = stack(
  dir: ttb,
  spacing: 0.22cm,
  text(size: 10pt, weight: "semibold", fill: title-color, tracking: 0.06em)[#title],
  par(leading: 0.56em, text(size: 13.5pt, fill: ink)[#body]),
)

#grid(
  columns: (1.06fr, 0.98fr),
  gutter: 1.1cm,
  align: top,
  [
    #text(size: 9pt, weight: "medium", fill: muted, tracking: 0.08em)[EVERY DAY (ALL 3)]
    #v(0.22cm)
    #stepper-item(
      [01],
      [Day #emph[t] - 7 confirmed #v(0.5cm)],
      [Update counters (all 3)],
      connector: 0.9cm,
    )
    #v(0.18cm)
    #text(size: 9pt, weight: "medium", fill: accent, tracking: 0.08em)[RETRAINING LOOP]
    #v(0.22cm)
    #stepper-item(
      [02],
      [Trigger? #v(0.5cm)],
      [Fixed: no, Weekly: 7d, Alert: > 5 pt drop],
      connector: 1.1cm,
    )
    #v(0.16cm)
    #stepper-item(
      [03],
      [7-day check #v(0.5cm)],
      [Replace if New $gt.eq$ Active then 7d pause],
      last: true,
    )
  ],
  [
    #v(0.1cm)
    #editorial-block(
      [FEATURE UPDATE, ALWAYS ON #v(0.2cm)],
      [Labels at #emph[t] - 7 update counters daily. Hacked readers are flagged in 7 days, even with Fixed.],
      title-color: heading-gray,
    )
    #v(0.9cm)
    #editorial-block(
      [MODEL RETRAINING, PASSIVE VS. ACTIVE #v(0.2cm)],
      [Retrain on 28 days every week (Weekly, passive) or on a recall drop (Alert, active).],
      title-color: accent,
    )
    #v(0.9cm)
    #editorial-block(
      [SAFETY GUARDS #v(0.2cm)],
      [Replace only if New $gt.eq$ Active over 7 days, then pause 7 days to avoid repeat alerts.],
      title-color: heading-gray,
    )
  ],
)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 4 · Baseline & API (Text + mini-KPIs LEFT, SVG RIGHT)
// ---------------------------------------------------------------------------
#slide-title([03 - BASELINE & API], [From Baseline Model to Cloud Run API], gap: 0.4cm)

#let mini-kpi(val, label) = stack(
  dir: ttb,
  spacing: 0.14cm,
  text(size: 16.5pt, weight: "semibold", fill: ink)[#val],
  text(size: 11.5pt, fill: muted)[#label],
)

#grid(
  columns: (1.04fr, 1.0fr),
  gutter: 1.15cm,
  align: (top, horizon),
  [
    #v(0.3cm)
    #text(size: 9.5pt, fill: accent, tracking: 0.08em, weight: "medium")[
      ITERATION 1 - BASELINE MODEL
    ]
    #v(0.18cm)
    #[
      #set list(spacing: 1.5em)
      - 24 repeatable runs (unique digital ID).
      - Card-reader history adds +487 frauds (74.8% recall).
    ]

    #v(0.4cm)
    #line(length: 100%, stroke: 0.6pt + line-gray)
    #v(0.4cm)

    #text(size: 9.5pt, fill: accent, tracking: 0.08em, weight: "medium")[
      ITERATION 2 - CLOUD RUN API
    ]
    #v(0.16cm)
    #text(size: 14.5pt, fill: ink)[
      Same model on Cloud Run, tested on 1,000 live calls.
    ]
    #v(0.35cm)

    #grid(
      columns: (1fr, 1fr, 1fr),
      gutter: 0.45cm,
      mini-kpi([259.6 ms], [p95 latency]), mini-kpi([0.10%], [error rate]), mini-kpi([377.2 ms], [cold start]),
    )
  ],
  [
    #align(center + horizon, image("fig_baseline_en.svg", width: 100%))
  ],
)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 5 · Frozen Protocol (Fact column LEFT, 3 bullets RIGHT)
// ---------------------------------------------------------------------------
#slide-title([04 - FROZEN PROTOCOL], [Strict Rules Before Opening the 10 Final Weeks], gap: 0.65cm)

#grid(
  columns: (0.94fr, 1.1fr),
  gutter: 1.4cm,
  align: top,
  [
    #block(
      width: 100%,
      fill: soft-bg,
      inset: (left: 16pt, right: 14pt, top: 14pt, bottom: 14pt),
      stroke: (left: 2pt + accent),
      [
        #text(size: 9.5pt, fill: muted, tracking: 0.08em)[LOCKED VERSION]
        #v(0.1cm)
        #text(size: 14pt, weight: "semibold", fill: accent)[`final-replay-v1`]

        #v(0.45cm)
        #text(size: 9.5pt, fill: muted, tracking: 0.08em)[10 UNSEEN WEEKS]
        #v(0.1cm)
        #text(size: 14pt, weight: "semibold", fill: ink)[17 July – 24 Sept 2018]
        #v(0.06cm)
        #text(size: 12pt, fill: muted)[670,832 payments · 5,927 frauds]

        #v(0.45cm)
        #text(size: 9.5pt, fill: muted, tracking: 0.08em)[ALERT LIMIT]
        #v(0.1cm)
        #text(size: 14pt, weight: "semibold", fill: ink)[7-day recall < 70.94%]
        #v(0.06cm)
        #text(size: 12pt, fill: muted)[> 5 pts below 75.94% validation]

        #v(0.45cm)
        #text(size: 9.5pt, fill: muted, tracking: 0.08em)[PAUSE & CHECK]
        #v(0.1cm)
        #text(size: 14pt, weight: "semibold", fill: ink)[7d wait · Keep $gt.eq$ active]
      ],
    )
  ],
  [
    #v(0.5cm)
    #editorial-block(
      [NO TUNING ON THE TEST #v(0.4cm)],
      [Freezing the version first stops tuning on the final test.],
      title-color: heading-gray,
    )
    #v(0.55cm)
    #editorial-block(
      [JUNE VALIDATION REFERENCE #v(0.4cm)],
      [The 75.94% reference comes from the June validation week (5–11 June).],
      title-color: accent,
    )
    #v(0.55cm)
    #editorial-block(
      [FAIR & VERIFIED REPLAY #v(0.4cm)],
      [All strategies replay identical payments, verified by a second teammate.],
      title-color: heading-gray,
    )
  ],
)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 6 · 10-Week Results (SVG + airy 3-row table)
// ---------------------------------------------------------------------------
#slide-title([05 - 10-WEEK RESULTS], [Stable 10 Weeks: Alert Matches Weekly (0 Retrains)], gap: 0.08cm)

#align(center, image("fig_weekly_en.svg", height: 5.05cm))
#v(0.12cm)

#set text(size: 13.5pt)
#table(
  columns: (0.95fr, 0.9fr, 1.15fr, 1.5fr, 0.85fr),
  align: (left, right, right, right, right),
  inset: (x: 10pt, y: 7pt),
  stroke: (x, y) => if y == 0 {
    (bottom: 1pt + heading-gray)
  } else {
    (bottom: 0.5pt + line-gray)
  },
  table.header(
    [#text(weight: "semibold", fill: heading-gray)[Strategy]],
    [#text(weight: "semibold", fill: heading-gray)[Recall\@100]],
    [#text(weight: "semibold", fill: heading-gray)[Frauds Caught]],
    [#text(weight: "semibold", fill: heading-gray)[Retrains (Rejected)]],
    [#text(weight: "semibold", fill: heading-gray)[Train Time]],
  ),
  [Fixed], [74.78%], [4,432 / 5,927], [0 (0)], [0 s],
  [Weekly], [74.96%], [4,443 / 5,927], [10 (6 rejected)], [5m 43s],
  [#text(weight: "semibold", fill: accent)[Alert]],
  [#text(weight: "semibold", fill: accent)[74.78%]],
  [#text(weight: "semibold", fill: accent)[4,432 / 5,927]],
  [#text(weight: "semibold", fill: accent)[0 (0)]],
  [#text(weight: "semibold", fill: accent)[0 s]],
)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 7 · Analysis (3 editorial blocks LEFT, 3 KPIs + W1–W10 strip RIGHT)
// ---------------------------------------------------------------------------
#slide-title([06 - ANALYSIS], [Why Weekly Retraining Added Only 11 Frauds], gap: 0.45cm)

#let week-dot(label, kept: false) = stack(
  dir: ttb,
  spacing: 0.12cm,
  align(center, circle(
    radius: 3.1pt,
    fill: if kept { accent } else { rgb("#CBD5E1") },
    stroke: none,
  )),
  align(center, text(
    size: 7.5pt,
    weight: if kept { "semibold" } else { "regular" },
    fill: if kept { accent } else { muted },
  )[#label]),
)

#grid(
  columns: (1.18fr, 0.82fr),
  gutter: 1.35cm,
  align: top,
  [
    #editorial-block(
      [FRESH FEATURES DO MOST OF THE WORK #v(0.2cm)],
      [Daily card-reader updates at #emph[t] - 7 already catch routine fraud shifts without retraining.],
      title-color: heading-gray,
    )
    #v(0.45cm)
    #editorial-block(
      [THE 7-DAY CHECK PREVENTS HARM #v(0.2cm)],
      [Short 28-day windows add random noise in calm weeks; without it, 6 worse models go live.],
      title-color: accent,
    )
    #v(0.45cm)
    #editorial-block(
      [WHAT ZERO ALERTS REALLY PROVES #v(0.2cm)],
      [No false alarms in steady weeks, not fast recovery after a sudden new attack.],
      title-color: heading-gray,
    )
  ],
  [
    #let big-kpi(val, sub) = stack(
      dir: ttb,
      spacing: 0.2cm,
      text(size: 21pt, weight: "semibold", fill: accent)[#val],
      text(size: 12pt, fill: muted)[#sub],
    )

    #big-kpi([+11 frauds #v(0.2cm)], [over 10 weeks (4,443 vs. 4,432)])
    #v(0.45cm)
    #big-kpi([6 / 10 rejected #v(0.2cm)], [weekly models failed the 7-day check])
    #v(0.24cm)
    #grid(
      columns: (1fr,) * 10,
      gutter: 2pt,
      week-dot([W1]),
      week-dot([W2]),
      week-dot([W3]),
      week-dot([W4], kept: true),
      week-dot([W5]),
      week-dot([W6]),
      week-dot([W7], kept: true),
      week-dot([W8]),
      week-dot([W9], kept: true),
      week-dot([W10], kept: true),
    )
    #v(0.45cm)
    #big-kpi([+0.18 pt #v(0.2cm)], [recall gain for 5m 43s training])
  ],
)

#v(0.45cm)
#line(length: 100%, stroke: 0.6pt + line-gray)
#v(0.22cm)
#par(leading: 0.55em)[
  #text(size: 13pt, weight: "semibold", fill: accent)[MLOps takeaway:]
  #text(
    size: 13pt,
    fill: ink,
  )[ Always gate new models before deployment, and verify whether fresh features already match periodic retraining.]
]

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 8 · Architecture (Simplified Architecture Flowchart matching docs/architecture.md)
// ---------------------------------------------------------------------------
#slide-title([07 - ARCHITECTURE], [How the Full System Fits Together], gap: 0.3cm)

#let zone(x, y, w, h, title, tag, accent-title: false) = {
  place(top + left, dx: x, dy: y, rect(
    width: w,
    height: h,
    fill: soft-bg,
    radius: 4pt,
    stroke: 0.7pt + line-gray,
  ))
  place(top + left, dx: x + 0.3cm, dy: y + 0.22cm, text(
    size: 8.5pt,
    weight: "semibold",
    fill: if accent-title { accent } else { heading-gray },
    tracking: 0.06em,
  )[#title])
  place(top + left, dx: x + w - 1.9cm, dy: y + 0.23cm, box(
    width: 1.6cm,
    align(right, text(size: 8pt, weight: "medium", fill: if accent-title { accent } else { muted })[#tag]),
  ))
}

#let node(x, y, w, h, title, sub, top-bar: none, bg: white, border: line-gray) = {
  let stroke-val = if top-bar != none {
    (top: 2pt + top-bar, rest: 0.7pt + border)
  } else {
    0.7pt + border
  }
  place(top + left, dx: x, dy: y, rect(
    width: w,
    height: h,
    fill: bg,
    radius: 3pt,
    stroke: stroke-val,
    inset: (x: 4pt, y: 4pt),
    align(center + horizon, stack(
      dir: ttb,
      spacing: 0.14cm,
      text(size: 9.2pt, weight: "semibold", fill: ink)[#title],
      text(size: 8pt, fill: muted)[#sub],
    )),
  ))
}

#let arrow-r(x1, x2, y, col: muted) = {
  place(top + left, line(start: (x1, y), end: (x2 - 0.12cm, y), stroke: 0.9pt + col))
  place(top + left, polygon(fill: col, (x2, y), (x2 - 0.15cm, y - 0.09cm), (x2 - 0.15cm, y + 0.09cm)))
}

#let arrow-lr(x1, x2, y, col: muted) = {
  place(top + left, line(start: (x1 + 0.12cm, y), end: (x2 - 0.12cm, y), stroke: 0.9pt + col))
  place(top + left, polygon(fill: col, (x1, y), (x1 + 0.15cm, y - 0.09cm), (x1 + 0.15cm, y + 0.09cm)))
  place(top + left, polygon(fill: col, (x2, y), (x2 - 0.15cm, y - 0.09cm), (x2 - 0.15cm, y + 0.09cm)))
}

#let arrow-u(x, y1, y2, col: muted) = {
  place(top + left, line(start: (x, y1), end: (x, y2 + 0.12cm), stroke: 0.9pt + col))
  place(top + left, polygon(fill: col, (x, y2), (x - 0.09cm, y2 + 0.15cm), (x + 0.09cm, y2 + 0.15cm)))
}

#let arrow-d(x, y1, y2, col: muted) = {
  place(top + left, line(start: (x, y1), end: (x, y2 - 0.12cm), stroke: 0.9pt + col))
  place(top + left, polygon(fill: col, (x, y2), (x - 0.09cm, y2 - 0.15cm), (x + 0.09cm, y2 - 0.15cm)))
}

#let arrow-ud(x, y1, y2, col: muted) = {
  place(top + left, line(start: (x, y1 + 0.12cm), end: (x, y2 - 0.12cm), stroke: 0.9pt + col))
  place(top + left, polygon(fill: col, (x, y1), (x - 0.09cm, y1 + 0.15cm), (x + 0.09cm, y1 + 0.15cm)))
  place(top + left, polygon(fill: col, (x, y2), (x - 0.09cm, y2 - 0.15cm), (x + 0.09cm, y2 - 0.15cm)))
}

#v(1fr)
#box(width: 21.7cm, height: 9.35cm)[
  // -------------------------------------------------------------------------
  // 1. All four subgraph zone backgrounds first (clean z-order)
  // -------------------------------------------------------------------------
  #zone(0cm, 0cm, 10.65cm, 3.15cm, [1. TRAIN & STORE], [Seminar])
  #zone(11.45cm, 0cm, 10.25cm, 3.15cm, [2. SERVE API], [Iter. 2], accent-title: true)
  #zone(0cm, 4.3cm, 11.35cm, 5.05cm, [3. DAILY REPLAY], [Iter. 3], accent-title: true)
  #zone(12.1cm, 4.3cm, 9.6cm, 5.05cm, [4. RETRAIN LOOP], [Iter. 3], accent-title: true)

  // -------------------------------------------------------------------------
  // 2. Nodes and internal arrows inside Zone 1 (Train & Store)
  // -------------------------------------------------------------------------
  #node(0.3cm, 0.85cm, 2.85cm, 1.9cm, [GitHub & CI], [139 tests - OIDC])
  #arrow-r(3.15cm, 3.7cm, 1.8cm)
  #node(3.7cm, 0.85cm, 2.95cm, 1.9cm, [DVC Pipeline], [Prep - Train - Eval])
  #arrow-lr(6.65cm, 7.2cm, 1.8cm)
  #node(7.2cm, 0.85cm, 3.15cm, 1.9cm, [Cloud Storage], [Data - Models - Logs], top-bar: ink)

  // -------------------------------------------------------------------------
  // 3. Nodes and internal arrows inside Zone 2 (Serve API)
  // -------------------------------------------------------------------------
  #node(11.75cm, 0.85cm, 2.95cm, 1.9cm, [BentoML + Docker], [Model + SHA-256])
  #arrow-r(14.7cm, 15.2cm, 1.8cm)
  #node(15.2cm, 0.85cm, 2.8cm, 1.9cm, [Artifact Registry], [Versioned image])
  #arrow-r(18.0cm, 18.5cm, 1.8cm)
  #node(18.5cm, 0.85cm, 2.9cm, 1.9cm, [Cloud Run API], [POST /score], top-bar: accent)

  // -------------------------------------------------------------------------
  // 4. Nodes and internal arrows inside Zone 3 (Daily Replay)
  // -------------------------------------------------------------------------
  #node(0.3cm, 5.1cm, 2.85cm, 1.75cm, [Daily Payments], [Chronological])
  #arrow-r(3.15cm, 3.65cm, 5.98cm)
  #node(3.65cm, 5.1cm, 2.95cm, 1.75cm, [Past Features], [Client & reader])
  #arrow-r(6.6cm, 7.1cm, 5.98cm)
  #node(7.1cm, 5.1cm, 3.95cm, 1.75cm, [Active Model Score], [100 alerts - Recall\@100], top-bar: accent)

  #node(3.65cm, 7.55cm, 2.95cm, 1.45cm, [Labels at #emph[t] - 7], [7-day delay], bg: wait-bg, border: accent)
  #place(top + left, line(start: (1.72cm, 6.85cm), end: (1.72cm, 8.28cm), stroke: 0.9pt + muted))
  #arrow-r(1.72cm, 3.65cm, 8.28cm)
  #place(top + left, dx: 1.9cm, dy: 7.88cm, text(size: 8pt, fill: muted)[+7 days])
  #arrow-u(5.12cm, 7.55cm, 6.85cm, col: accent)
  #place(top + left, dx: 5.25cm, dy: 7.05cm, text(size: 7.5pt, fill: accent)[Counters])
  #place(top + left, line(start: (6.6cm, 8.28cm), end: (7.75cm, 8.28cm), stroke: 0.9pt + muted))
  #arrow-u(7.75cm, 8.28cm, 6.85cm)

  // -------------------------------------------------------------------------
  // 5. Nodes and internal arrows inside Zone 4 (Retrain Loop)
  // -------------------------------------------------------------------------
  #node(12.4cm, 5.1cm, 2.65cm, 1.75cm, [Trigger?], [Weekly or Alert])
  #arrow-r(15.05cm, 15.45cm, 5.98cm)
  #node(15.45cm, 5.1cm, 2.65cm, 1.75cm, [Train 28d], [Confirmed days])
  #arrow-r(18.1cm, 18.5cm, 5.98cm)
  #node(18.5cm, 5.1cm, 2.9cm, 1.75cm, [7-Day Gate], [New $gt.eq$ Active?], top-bar: accent)

  #arrow-d(20.15cm, 6.85cm, 7.55cm)
  #place(top + left, dx: 20.3cm, dy: 7.04cm, text(size: 7.8pt, fill: muted)[No])
  #node(18.5cm, 7.55cm, 2.9cm, 1.45cm, [Keep Active], [No swap])

  #place(top + left, line(start: (19.05cm, 6.85cm), end: (19.05cm, 7.26cm), stroke: 0.9pt + accent))
  #place(top + left, line(start: (19.05cm, 7.26cm), end: (15.1cm, 7.26cm), stroke: 0.9pt + accent))
  #arrow-d(15.1cm, 7.26cm, 7.55cm, col: accent)
  #place(top + left, dx: 16.95cm, dy: 6.95cm, text(size: 7.8pt, weight: "semibold", fill: accent)[Yes])
  #node(12.4cm, 7.55cm, 5.4cm, 1.45cm, [Activate New Model], [Tag `final-replay-v1` - 7d pause], top-bar: accent)

  // -------------------------------------------------------------------------
  // 6. All cross-zone connectors drawn LAST (cleanly on top of zone edges)
  // -------------------------------------------------------------------------
  // Zone 1 (GCS) -> Zone 2 (BentoML + Docker)
  #arrow-r(10.35cm, 11.75cm, 1.8cm)
  #place(top + left, dx: 10.45cm, dy: 1.38cm, box(width: 1.2cm, align(center, text(size: 7.8pt, fill: muted)[Model])))

  // Zone 1 (GCS) <-> Zone 3 (Replay)
  #arrow-ud(8.75cm, 2.75cm, 4.3cm)
  #place(top + left, dx: 5.15cm, dy: 3.52cm, box(width: 3.45cm, align(right, text(
    size: 8pt,
    fill: muted,
  )[Payments, model & logs])))

  // Dashed link: Shared scoring code between Zone 3 and Zone 2
  #place(top + left, line(start: (10.55cm, 4.18cm), end: (10.55cm, 3.72cm), stroke: (
    paint: muted,
    thickness: 0.8pt,
    dash: "dashed",
  )))
  #place(top + left, line(start: (10.55cm, 3.72cm), end: (13.22cm, 3.72cm), stroke: (
    paint: muted,
    thickness: 0.8pt,
    dash: "dashed",
  )))
  #place(top + left, line(start: (13.22cm, 3.72cm), end: (13.22cm, 2.88cm), stroke: (
    paint: muted,
    thickness: 0.8pt,
    dash: "dashed",
  )))
  #place(top + left, polygon(fill: muted, (13.22cm, 2.75cm), (13.13cm, 2.9cm), (13.31cm, 2.9cm)))
  #place(top + left, polygon(fill: muted, (10.55cm, 4.3cm), (10.46cm, 4.15cm), (10.64cm, 4.15cm)))
  #place(top + left, dx: 13.42cm, dy: 3.52cm, text(size: 8pt, fill: muted)[Same scoring code])

  // Zone 3 (Active Model Score) -> Zone 4 (Trigger?)
  #arrow-r(11.05cm, 12.4cm, 5.98cm)
  #place(top + left, dx: 11.15cm, dy: 5.54cm, box(width: 1.15cm, align(center, text(size: 7.8pt, fill: muted)[Recall])))

  // Zone 4 (Activate New Model) -> Zone 3 (Active Model Score)
  #place(top + left, line(start: (12.4cm, 8.28cm), end: (9.15cm, 8.28cm), stroke: 1.0pt + accent))
  #arrow-u(9.15cm, 8.28cm, 6.85cm, col: accent)
  #place(top + left, dx: 8.6cm, dy: 8.44cm, box(width: 2.65cm, align(center, text(
    size: 7.8pt,
    weight: "medium",
    fill: accent,
  )[New active model])))
]
#v(1.1fr)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 9 · Verdict & Next Step (Airy SMART table + 2 clean bottom columns)
// ---------------------------------------------------------------------------
#slide-title([08 - VERDICT & NEXT STEP], [All Targets Passed - Next Step: Test a Sudden Change], gap: 0.4cm)

#let smart-cell(main, sub) = stack(
  dir: ttb,
  spacing: 0.14cm,
  text(size: 13.5pt, fill: ink)[#main],
  text(size: 11.5pt, fill: muted)[#sub],
)

#set text(size: 13.5pt)
#table(
  columns: (1.08fr, 1.55fr, 1.62fr, 0.48fr),
  align: (left, left, left, right),
  inset: (x: 10pt, y: 10pt),
  stroke: (x, y) => if y == 0 {
    (bottom: 1pt + heading-gray)
  } else {
    (bottom: 0.5pt + line-gray)
  },
  table.header(
    [#text(weight: "semibold", fill: heading-gray)[SMART Goal]],
    [#text(weight: "semibold", fill: heading-gray)[Target]],
    [#text(weight: "semibold", fill: heading-gray)[Measured Result]],
    [#text(weight: "semibold", fill: heading-gray)[Verdict]],
  ),
  [1\. Baseline],
  smart-cell([24 repeatable runs #v(0.2cm)], [$lt.eq$ 0.001 gap across runs]),
  smart-cell([74.8% Recall\@100 #v(0.2cm)], [$lt.eq$ 0.001 gap across runs]),
  [#text(weight: "semibold", fill: accent)[PASS]],

  [2\. Cloud Run API],
  smart-cell([p95 < 500 ms #v(0.2cm)], [error rate < 1%]),
  smart-cell([259.6 ms p95 #v(0.2cm)], [0.10% error rate]),
  [#text(weight: "semibold", fill: accent)[PASS]],

  [3\. Alert vs. Weekly],
  smart-cell([$gt.eq$ 95% of Weekly recall #v(0.2cm)], [−50% retrain tries]),
  smart-cell([99.8% of Weekly recall #v(0.2cm)], [0 vs. 10 retrains]),
  [#text(weight: "semibold", fill: accent)[PASS]],
)

#v(0.3cm)

#grid(
  columns: (1fr, 1fr),
  gutter: 1.8cm,
  align: top,
  stack(
    dir: ttb,
    spacing: 0.4cm,
    text(size: 10pt, weight: "semibold", fill: accent, tracking: 0.08em)[LIMIT],
    par(leading: 0.56em, text(size: 13.5pt, fill: ink)[
      These 10 simulated weeks had no sudden change in fraud, so alerts stayed silent.
    ]),
  ),
  stack(
    dir: ttb,
    spacing: 0.4cm,
    text(size: 10pt, weight: "semibold", fill: accent, tracking: 0.08em)[NEXT STEP],
    par(leading: 0.56em, text(size: 13.5pt, fill: ink)[
      Inject a sudden new fraud pattern to test how fast the alert reacts.
    ]),
  ),
)

#pagebreak()

// ---------------------------------------------------------------------------
// Slide 10 · Questions
// ---------------------------------------------------------------------------
#v(1fr)
#text(size: 9.5pt, fill: accent, tracking: 0.08em, weight: "medium")[
  THANK YOU
]
#v(0.45cm)
#text(size: 29pt, weight: "semibold", fill: ink)[
  Questions?
]
#v(0.45cm)
#text(size: 16.5pt, fill: muted)[
  We are happy to discuss the results, the 7-day delay, or the architecture.
]
#v(1.45cm)
#line(length: 100%, stroke: 0.5pt + line-gray)
#v(0.45cm)
#text(size: 14pt, fill: ink)[
  Némo Mantero - Arlind Baftiju - Sherazade Ligali - Nicolas Rivier
]
#v(0.16cm)
#text(size: 13pt, fill: muted)[
  MLOps Final Project - 14 December 2026
]
#v(1.1fr)
