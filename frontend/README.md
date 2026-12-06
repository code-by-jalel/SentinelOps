# Frontend

Member 4 owns the React + TypeScript dashboard. It reads health, events, incidents and incident details only through the centralized `src/services/api.ts` client. Configure `VITE_API_BASE_URL` to the published backend URL (default `http://localhost:8000/api/v1` in the browser). Run `npm install && npm run dev`; validate with `npm run build`. It currently displays live counts, recent data, connection state, and stored reports; analysis is requested through the documented backend API.
