import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Agent configuration
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not ANTHROPIC_API_KEY:
    raise ValueError(
        "ANTHROPIC_API_KEY not found in environment. "
        "Please add it to your .env file"
    )

# Paths
REPO_ROOT = Path(__file__).parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

# Model configuration
MODEL = "claude-sonnet-4-20250514"  # The latest and greatest
MAX_ITERATIONS = 30  # Safety limit for agent loops
TEMPERATURE = 0.7

# Tool execution settings
ALLOW_FILE_WRITES = True
ALLOW_SCRIPT_EXECUTION = True
