# Statistics page

Teacher dashboard built from the analytics part of the API specification
(most asked topics, question clusters, test results, activity, AI summary).

## Open it

```sh
cd frontend
npm run dev
```

Then open http://localhost:5173/statistics.html. The page has its own entry
(`frontend/statistics.html` → `main.tsx`) and does not change the main app.

## Data source

By default the page uses sample data from `mockData.ts`, shaped like the
specification examples. To call the backend instead, create `frontend/.env.local`:

```sh
VITE_STATS_SOURCE=api
VITE_STATS_SUBJECT_ID=sub_math
```

The backend requires a signed-in teacher; without a session the page shows a
sign-in message.

## Subjects

The page first loads the teacher's subjects (`GET /api/subjects`) and shows
statistics for one of them. The subject picker in the header switches between
them; the choice is kept in the URL, for example `statistics.html?subject=sub_bio`.

## Files

- `types.ts`: response types for the analytics endpoints.
- `api.ts`: one function per endpoint, with mock or real data.
- `mockData.ts` and `mockSubjects.ts`: sample responses for three subjects.
- `format.ts`: number, rate, date, and period helpers.
- `usePagedList.ts`: topic filter and cursor pagination for lists.
- `StatisticsPage.tsx`: page layout, the "Overview by week" and
  "Tests & topics" tabs, and data loading.
- `sections/`: KPI tiles, weekly results, topics, questions, activity, test
  results, test questions, and the AI teaching summary card.
- `statistics.css`: Folio-style styles, all scoped under `.stats`.

Weekly results and the comparison with the previous period call
`/analytics/tests` once per week and once for the previous period; no data
beyond the specification is needed.
