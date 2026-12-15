"""Application settings, read from environment variables (and the .env file)."""

import os

from dotenv import load_dotenv

# Read the .env file (if it exists) into environment variables.
# Variables already set in the shell take precedence over the file.
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./jobtracker.db")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
PROFILE_PATH = os.getenv("PROFILE_PATH", "profile.example.md")
# Where the MCP server finds the running JobTracker API
API_URL = os.getenv("JOBTRACKER_API_URL", "http://127.0.0.1:8000")
