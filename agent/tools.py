"""
Tools that the agent can use to interact with the codebase.
"""
import subprocess
import json
from pathlib import Path
from typing import Optional, List, Dict, Any
from .config import REPO_ROOT, SCRIPTS_DIR, ALLOW_FILE_WRITES, ALLOW_SCRIPT_EXECUTION


def read_file(file_path: str) -> dict:
    """
    Read the contents of a file.
    """
    try:
        full_path = REPO_ROOT / file_path
        if not full_path.exists():
            return {"success": False, "error": f"File not found: {file_path}"}
        if not full_path.is_file():
            return {"success": False, "error": f"Path is not a file: {file_path}"}
        content = full_path.read_text(encoding="utf-8")
        return {
            "success": True,
            "content": content,
            "path": str(full_path),
            "lines": len(content.splitlines())
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def write_file(file_path: str, content: str) -> dict:
    """
    Write content to a file. Creates parent directories if needed.
    """
    if not ALLOW_FILE_WRITES:
        return {"success": False, "error": "File writes are disabled"}
    try:
        full_path = REPO_ROOT / file_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content, encoding="utf-8")
        return {
            "success": True,
            "path": str(full_path),
            "bytes_written": len(content.encode("utf-8"))
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def list_directory(dir_path: str = ".", include_hidden: bool = False) -> dict:
    """
    List contents of a directory.
    """
    try:
        full_path = REPO_ROOT / dir_path
        if not full_path.exists():
            return {"success": False, "error": f"Directory not found: {dir_path}"}
        if not full_path.is_dir():
            return {"success": False, "error": f"Path is not a directory: {dir_path}"}
        files, directories = [], []
        for item in full_path.iterdir():
            if not include_hidden and item.name.startswith('.'):
                continue
            if item.is_file():
                files.append({
                    "name": item.name,
                    "size": item.stat().st_size,
                    "extension": item.suffix
                })
            elif item.is_dir():
                directories.append(item.name)
        return {
            "success": True,
            "path": str(full_path),
            "files": sorted(files, key=lambda x: x["name"]),
            "directories": sorted(directories),
            "total_files": len(files),
            "total_directories": len(directories)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def run_python_script(script_path: str, args: Optional[List[str]] = None) -> dict:
    """
    Run a Python script in the project.
    """
    if not ALLOW_SCRIPT_EXECUTION:
        return {"success": False, "error": "Script execution is disabled"}
    try:
        full_path = REPO_ROOT / script_path
        if not full_path.exists():
            return {"success": False, "error": f"Script not found: {script_path}"}
        venv_python = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
        if not venv_python.exists():
            venv_python = REPO_ROOT / ".venv" / "bin" / "python"
        cmd = [str(venv_python), str(full_path)]
        if args:
            cmd.extend(args)
        result = subprocess.run(
            cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=300
        )
        return {
            "success": result.returncode == 0,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.returncode,
            "command": " ".join(cmd)
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Script execution timed out (5 minutes)"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def search_files(pattern: str, directory: str = "scripts") -> dict:
    """
    Search for files matching a pattern.
    """
    try:
        full_path = REPO_ROOT / directory
        if not full_path.exists():
            return {"success": False, "error": f"Directory not found: {directory}"}
        matches = []
        for item in full_path.glob(pattern):
            if item.is_file():
                matches.append({
                    "path": str(item.relative_to(REPO_ROOT)),
                    "name": item.name,
                    "size": item.stat().st_size
                })
        return {
            "success": True,
            "matches": sorted(matches, key=lambda x: x["path"]),
            "count": len(matches),
            "pattern": pattern,
            "searched_in": directory
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


TOOL_DEFINITIONS = [
    {"name": "read_file", "description": "Read a file.", "input_schema": {"type": "object"}},
    {"name": "write_file", "description": "Write content to a file.", "input_schema": {"type": "object"}},
    {"name": "list_directory", "description": "List a directory.", "input_schema": {"type": "object"}},
    {"name": "run_python_script", "description": "Execute a Python script.", "input_schema": {"type": "object"}},
    {"name": "search_files", "description": "Search files.", "input_schema": {"type": "object"}}
]


def execute_tool(tool_name: str, tool_input: dict) -> dict:
    """
    Execute a tool by name.
    """
    tools = {
        "read_file": read_file,
        "write_file": write_file,
        "list_directory": list_directory,
        "run_python_script": run_python_script,
        "search_files": search_files
    }
    if tool_name not in tools:
        return {"success": False, "error": f"Unknown tool: {tool_name}"}
    try:
        return tools[tool_name](**tool_input)
    except TypeError as e:
        return {"success": False, "error": f"Invalid tool input: {e}"}
    except Exception as e:
        return {"success": False, "error": f"Tool execution failed: {e}"}
