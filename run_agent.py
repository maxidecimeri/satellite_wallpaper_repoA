"""
Simple script to run the agent from the command line.
"""
import sys
from pathlib import Path
from agent.agent import Agent, main as agent_main   # ✅ fixed line

def main():
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
        agent = Agent()
        result = agent.run(task, verbose=True)

        if not result["success"]:
            print(f"\nTask failed: {result.get('error')}")
            sys.exit(1)
    else:
        agent_main()

if __name__ == "__main__":
    main()
