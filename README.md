# ShiftPilot

ShiftPilot is a shift-based security operations planning workspace. Its React/Vite frontend lives in `frontend/`; the FastAPI service and allocation engine live in `backend/`.

## Local development

Requirements: Node.js 20+ and Python 3.11+.

1. Install frontend dependencies at the project root with `npm install`.
2. Start the backend from `backend/`: `uvicorn app.main:app --reload --env-file .env`.
3. Start the frontend from the project root with `npm run dev` and open the Vite URL.
4. Set `VITE_API_URL` for the frontend if the API is not at `http://localhost:8000`.

## Access

ShiftPilot has no login or role-based access gate. The shared workspace is available to anyone who can reach the frontend and API.

## Vercel deployment

The repository root is the Vercel project root. `vercel.json` builds the frontend using the root npm scripts and publishes `dist/`. Set `VITE_API_URL` to the deployed Render API URL in Vercel. Add that Vercel origin to the backend's `CORS_ORIGINS` in Render. The API credentials belong only in Render environment variables.

## Roster and schedules

Roster management supports date-range, shift, status and analyst filters; the range also applies to CSV export. Date filters only change the visible preview and do not alter the imported workbook. Operational schedule times use Asia/Kolkata.

