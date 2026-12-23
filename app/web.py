"""Start the website: `python -m app.web` (then open http://localhost:8000)."""
import argparse
import os

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="JobFinder website")
    parser.add_argument("--host", default="127.0.0.1", help="Use 0.0.0.0 to open it to your network")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--demo", action="store_true",
                        help="Try it with made-up jobs and a made-up candidate (demo.db): no Ollama, no fetching")
    args = parser.parse_args()
    if args.demo:
        start_demo()
    print(f"JobFinder{' demo' if args.demo else ''}: http://localhost:{args.port}")
    uvicorn.run("app.api.main:app", host=args.host, port=args.port, log_level="warning")


def start_demo():
    os.environ.update(DATABASE_URL="sqlite:///./demo.db", STATE_DIR=".demo_state", DEMO_MODE="true")
    from app.database import SessionLocal, init_db
    from app.demo import is_seeded, seed
    init_db()
    with SessionLocal() as session:
        if not is_seeded(session):
            print(f"Demo: {seed(session)} made-up jobs scored against a made-up candidate (demo.db).")


if __name__ == "__main__":
    main()
