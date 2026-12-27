# Contest platform

Read ARCHITECTURE.md and DEVELOPMENT.md before making changes.

## Rules
- Build one phase at a time and wait for my approval before the next.
- Never run user code inside FastAPI, or expose hidden test cases.
- Write tests with each feature and report results honestly.
- Don't change the agreed stack without asking.
- Keep code concise and function-based, with minimal rewrites.
- Explain major decisions so I can learn from them.
- Update DEVELOPMENT.md after each phase.

## Commands
- Run: docker compose up --build
- Backend tests (in backend/): pytest
- Frontend tests (in frontend/): npm test