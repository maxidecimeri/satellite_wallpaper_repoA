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

def git_status() -> dict:
    """
    Get git status - shows modified, staged, and untracked files.
    
    Returns:
        dict with 'success', 'output', and optional 'error'
    """
    try:
        result = subprocess.run(
            ["git", "status", "--short"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": True,
            "output": result.stdout,
            "status_short": result.stdout,
            "command": "git status --short"
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_diff(file_path: Optional[str] = None, staged: bool = False) -> dict:
    """
    Show git diff for changes.
    
    Args:
        file_path: Optional specific file to diff (relative to repo root)
        staged: Show staged changes (git diff --cached)
    
    Returns:
        dict with 'success', 'diff', and optional 'error'
    """
    try:
        cmd = ["git", "diff"]
        if staged:
            cmd.append("--cached")
        if file_path:
            cmd.append(file_path)
        
        result = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": True,
            "diff": result.stdout,
            "command": " ".join(cmd)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_add(file_paths: List[str]) -> dict:
    """
    Stage files for commit.
    
    Args:
        file_paths: List of file paths to stage (relative to repo root)
    
    Returns:
        dict with 'success', 'output', and optional 'error'
    """
    try:
        cmd = ["git", "add"] + file_paths
        
        result = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "stderr": result.stderr,
            "files_staged": file_paths,
            "command": " ".join(cmd)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_commit(message: str) -> dict:
    """
    Commit staged changes with a message.
    
    Args:
        message: Commit message
    
    Returns:
        dict with 'success', 'output', and optional 'error'
    """
    try:
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "stderr": result.stderr,
            "message": message,
            "command": f'git commit -m "{message}"'
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_log(num_commits: int = 5) -> dict:
    """
    Show recent commit history.
    
    Args:
        num_commits: Number of recent commits to show
    
    Returns:
        dict with 'success', 'log', and optional 'error'
    """
    try:
        result = subprocess.run(
            ["git", "log", f"-{num_commits}", "--oneline", "--decorate"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": True,
            "log": result.stdout,
            "num_commits": num_commits,
            "command": f"git log -{num_commits} --oneline --decorate"
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_branch_info() -> dict:
    """
    Get current branch and list all branches.
    
    Returns:
        dict with 'success', 'current_branch', 'all_branches', and optional 'error'
    """
    try:
        # Get current branch
        current = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        # Get all branches
        branches = subprocess.run(
            ["git", "branch", "-a"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        return {
            "success": True,
            "current_branch": current.stdout.strip(),
            "all_branches": branches.stdout,
            "command": "git branch --show-current && git branch -a"
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
def git_push(remote: str = "origin", branch: Optional[str] = None) -> dict:
    """
    Push commits to remote repository.
    
    Args:
        remote: Remote name (default: "origin")
        branch: Branch name to push (default: current branch)
    
    Returns:
        dict with 'success', 'output', and optional 'error'
    """
    try:
        cmd = ["git", "push", remote]
        if branch:
            cmd.append(branch)
        
        result = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60  # Longer timeout for network operation
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "stderr": result.stderr,
            "remote": remote,
            "branch": branch or "(current branch)",
            "command": " ".join(cmd)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_pull(remote: str = "origin", branch: Optional[str] = None) -> dict:
    """
    Pull changes from remote repository.
    
    Args:
        remote: Remote name (default: "origin")
        branch: Branch name to pull (default: current branch)
    
    Returns:
        dict with 'success', 'output', and optional 'error'
    """
    try:
        cmd = ["git", "pull", remote]
        if branch:
            cmd.append(branch)
        
        result = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60  # Longer timeout for network operation
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "stderr": result.stderr,
            "remote": remote,
            "branch": branch or "(current branch)",
            "command": " ".join(cmd)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    
TOOL_DEFINITIONS = [
    {
        "name": "read_file",
        "description": "Read the contents of a file in the repository. Use this to examine code, configs, or any text file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file relative to repo root (e.g., 'scripts/fetch/working_fetcher.py')"
                }
            },
            "required": ["file_path"]
        }
    },
    {
        "name": "write_file",
        "description": "Write content to a file. Creates the file if it doesn't exist, overwrites if it does. Creates parent directories as needed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file relative to repo root"
                },
                "content": {
                    "type": "string",
                    "description": "Content to write to the file"
                }
            },
            "required": ["file_path", "content"]
        }
    },
    {
        "name": "list_directory",
        "description": "List all files and subdirectories in a directory. Useful for exploring the codebase structure.",
        "input_schema": {
            "type": "object",
            "properties": {
                "dir_path": {
                    "type": "string",
                    "description": "Directory path relative to repo root (default: '.')",
                    "default": "."
                },
                "include_hidden": {
                    "type": "boolean",
                    "description": "Include hidden files and directories (starting with '.')",
                    "default": False
                }
            }
        }
    },
    {
        "name": "run_python_script",
        "description": "Execute a Python script in the project using the virtual environment. Use this to test scripts or run existing functionality.",
        "input_schema": {
            "type": "object",
            "properties": {
                "script_path": {
                    "type": "string",
                    "description": "Path to Python script relative to repo root"
                },
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional command-line arguments to pass to the script",
                    "default": []
                }
            },
            "required": ["script_path"]
        }
    },
    {
        "name": "search_files",
        "description": "Search for files matching a glob pattern. Useful for finding specific files or file types.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern to match (e.g., '*.py', '**/*.json')"
                },
                "directory": {
                    "type": "string",
                    "description": "Directory to search in, relative to repo root",
                    "default": "scripts"
                }
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "git_status",
        "description": "Get git status showing modified, staged, and untracked files.",
        "input_schema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "git_diff",
        "description": "Show git diff for changes. Can show unstaged or staged changes, optionally for a specific file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Optional specific file to diff (relative to repo root)"
                },
                "staged": {
                    "type": "boolean",
                    "description": "Show staged changes (git diff --cached)",
                    "default": False
                }
            }
        }
    },
    {
        "name": "git_add",
        "description": "Stage files for commit. Use this before committing changes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of file paths to stage (relative to repo root)"
                }
            },
            "required": ["file_paths"]
        }
    },
    {
        "name": "git_commit",
        "description": "Commit staged changes with a message. Files must be staged first with git_add.",
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "Commit message describing the changes"
                }
            },
            "required": ["message"]
        }
    },
    {
        "name": "git_log",
        "description": "Show recent commit history.",
        "input_schema": {
            "type": "object",
            "properties": {
                "num_commits": {
                    "type": "integer",
                    "description": "Number of recent commits to show",
                    "default": 5
                }
            }
        }
    },
    {
        "name": "git_branch_info",
        "description": "Get current branch name and list all branches.",
        "input_schema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "git_push",
        "description": "Push commits to remote repository (GitHub). Uses your existing SSH keys or credentials.",
        "input_schema": {
            "type": "object",
            "properties": {
                "remote": {
                    "type": "string",
                    "description": "Remote name (default: 'origin')",
                    "default": "origin"
                },
                "branch": {
                    "type": "string",
                    "description": "Branch name to push (default: current branch)"
                }
            }
        }
    },
    {
        "name": "git_pull",
        "description": "Pull changes from remote repository (GitHub). Uses your existing SSH keys or credentials.",
        "input_schema": {
            "type": "object",
            "properties": {
                "remote": {
                    "type": "string",
                    "description": "Remote name (default: 'origin')",
                    "default": "origin"
                },
                "branch": {
                    "type": "string",
                    "description": "Branch name to pull (default: current branch)"
                }
            }
        }
    }
]


def execute_tool(tool_name: str, tool_input: dict) -> dict:
    """
    Execute a tool by name with given input.
    
    Args:
        tool_name: Name of the tool to execute
        tool_input: Dictionary of tool inputs
    
    Returns:
        Tool execution result as dict
    """
    tools = {
        "read_file": read_file,
        "write_file": write_file,
        "list_directory": list_directory,
        "run_python_script": run_python_script,
        "search_files": search_files,
        "git_status": git_status,
        "git_diff": git_diff,
        "git_add": git_add,
        "git_commit": git_commit,
        "git_log": git_log,
        "git_branch_info": git_branch_info,
        "git_push": git_push,
        "git_pull": git_pull
    }
    
    if tool_name not in tools:
        return {"success": False, "error": f"Unknown tool: {tool_name}"}
    
    try:
        return tools[tool_name](**tool_input)
    except TypeError as e:
        return {"success": False, "error": f"Invalid tool input: {e}"}
    except Exception as e:
        return {"success": False, "error": f"Tool execution failed: {e}"}

