"""
Main agent loop - orchestrates Claude API calls and tool execution.
"""
import json
from anthropic import Anthropic
from .config import ANTHROPIC_API_KEY, MODEL, MAX_ITERATIONS, TEMPERATURE, REPO_ROOT
from .tools import TOOL_DEFINITIONS, execute_tool

# System prompt that tells Claude about the codebase
SYSTEM_PROMPT = """You are an expert coding assistant helping with a Python satellite wallpaper project.

## Project Overview
This is a Windows desktop wallpaper system that:
- Downloads GOES-19 satellite imagery using Playwright
- Manages live satellite wallpapers via Wallpaper Engine
- Sets static wallpapers on multiple monitors
- Includes geographic metadata for images

## Current Structure
satellite_wallpaper_repoA/
├── scripts/
│ ├── companions/ (companion_selector.py)
│ ├── deploy/ (deploy-wallpaper.py, list_monitors.py, set_static_wallpapers.py)
│ ├── fetch/ (working_fetcher.py - Playwright automation)
│ └── metadata/ (config_loader.py, geo scripts)
├── agent/ (this agent system)
└── ... (config files, .env, etc.)

perl
Copy code

## Your Capabilities
You have access to tools that let you:
- Read and write files
- List directory contents
- Run Python scripts
- Search for files

## Guidelines
1. **Always read files before modifying them**
2. **Test changes when possible**
3. **Be surgical**
4. **Explain your reasoning**
5. **Ask for clarification**
6. **Respect existing patterns**

## Important Notes
- The user is on Windows, using PowerShell/Git Bash
- Python venv is at `.venv/`
- All paths should be relative to repo root
- The user wants to transition from Wallpaper Engine to a native video approach

When given a task, break it down into steps and execute them methodically. Always confirm success and report any issues clearly.
"""


class Agent:
    """Agent that uses Claude to work on the codebase."""
    
    def __init__(self):
        self.client = Anthropic(api_key=ANTHROPIC_API_KEY)
        self.conversation_history = []
    
    def run(self, task: str, verbose: bool = True) -> dict:
        """
        Execute a task using the agent.
        """
        if verbose:
            print(f"\n{'='*60}")
            print(f" AGENT TASK: {task}")
            print(f"{'='*60}\n")
        
        self.conversation_history = [{"role": "user", "content": task}]
        iteration = 0
        
        while iteration < MAX_ITERATIONS:
            iteration += 1
            if verbose:
                print(f"\n--- Iteration {iteration}/{MAX_ITERATIONS} ---")
            try:
                response = self.client.messages.create(
                    model=MODEL,
                    max_tokens=4096,
                    temperature=TEMPERATURE,
                    system=SYSTEM_PROMPT,
                    messages=self.conversation_history,
                    tools=TOOL_DEFINITIONS
                )
                if response.stop_reason == "end_turn":
                    final_text = self._extract_text_from_response(response)
                    if verbose:
                        print(f"\n✅ Task complete after {iteration} iteration(s)")
                        print(f"\n{final_text}")
                    return {"success": True, "result": final_text, "iterations": iteration}
                elif response.stop_reason == "tool_use":
                    self._process_tool_use(response, verbose)
                    continue
                else:
                    return {"success": False, "error": f"Unexpected stop_reason: {response.stop_reason}", "iterations": iteration}
            except Exception as e:
                if verbose:
                    print(f"\n Error: {e}")
                return {"success": False, "error": str(e), "iterations": iteration}
        if verbose:
            print(f"\nCAUTION  Reached maximum iterations ({MAX_ITERATIONS})")
        return {"success": False, "error": f"Reached maximum iterations ({MAX_ITERATIONS})", "iterations": iteration}
    
    def _process_tool_use(self, response, verbose):
        assistant_message = {"role": "assistant", "content": response.content}
        self.conversation_history.append(assistant_message)
        tool_results = []
        for block in response.content:
            if block.type == "text":
                if verbose:
                    print(f"\n Claude: {block.text}")
            elif block.type == "tool_use":
                tool_name = block.name
                tool_input = block.input
                if verbose:
                    print(f"\n Using tool: {tool_name}")
                    print(f"   Input: {json.dumps(tool_input, indent=2)}")
                result = execute_tool(tool_name, tool_input)
                if verbose:
                    if result.get("success"):
                        print(f"   Success")
                    else:
                        print(f"   Error: {result.get('error')}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result)
                })
        self.conversation_history.append({"role": "user", "content": tool_results})
    
    def _extract_text_from_response(self, response) -> str:
        texts = [block.text for block in response.content if block.type == "text"]
        return "\n\n".join(texts)


def main():
    print(" Satellite Wallpaper Agent")
    print("=" * 60)
    print("Type your task and press Enter. Type 'quit' to exit.\n")
    agent = Agent()
    while True:
        try:
            task = input("\n Task: ").strip()
            if not task:
                continue
            if task.lower() in ('quit', 'exit', 'q'):
                print("\n Goodbye!")
                break
            result = agent.run(task, verbose=True)
            if not result["success"]:
                print(f"\n  Task failed: {result.get('error')}")
        except KeyboardInterrupt:
            print("\n\n�� Goodbye!")
            break
        except Exception as e:
            print(f"\n Unexpected error: {e}")


if __name__ == "__main__":
    main()
