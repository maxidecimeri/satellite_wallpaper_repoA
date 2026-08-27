import sys, pathlib
from datetime import datetime
from agent.agent import Agent

task_file = sys.argv[1] if len(sys.argv) > 1 else "task.txt"
task = pathlib.Path(task_file).read_text(encoding="utf-8")
result = Agent().run(task, verbose=True)

out = pathlib.Path("agent_runs"); out.mkdir(exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
body = result.get("result") or result.get("error")
(out / f"{stamp}.md").write_text(f"# Task\n\n{task}\n\n# Result\n\n{body}\n", encoding="utf-8")
print(f"\nSaved to agent_runs/{stamp}.md")
