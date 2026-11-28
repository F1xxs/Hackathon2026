# Statistics page

Teacher dashboard built from the analytics part of the API specification
(most asked topics, question clusters, test results, activity, AI summary).

## Open it

```sh
cd frontend
npm run dev
```

Sign in as a teacher and open Analytics in the sidebar
(http://localhost:5173/#/analytics). Existing `statistics.html` links redirect to
this authenticated route; students cannot open it.

## Data source

By default the page calls the backend. To deliberately preview sample data, set
`VITE_STATS_SOURCE=mock` in `frontend/.env.local`. Available configuration:

```sh
VITE_STATS_SOURCE=api
VITE_STATS_SUBJECT_ID=sub_math
```

The backend requires a signed-in teacher; without a session the app shows login.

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
