# Bambu Panda Home: notes for AI coding assistants

Self-hosted web app to slice models (Bambu Studio CLI) and send them to a Bambu Lab printer. Read
`.claude/skills/bambu-panda-home/SKILL.md` for the full guide; the short version:

- Python 3.12, FastAPI, a single-file front end (`app/static/index.html`, no build step). The slicer is a separate
  container (`slicer/`).
- Tests: `python -m pytest -q -p no:cacheprovider tests`. They use `MOCK_PRINTER=1`; never need a real printer.
- UI text and messages are in English. No IP addresses, serials, access codes or host names in the repo.
- Keep it working for people who only use Docker (`docker compose up`) without Kubernetes or an identity provider.
- Commit messages: plain, no `Co-Authored-By` trailers or generated-by lines.
