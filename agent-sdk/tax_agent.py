"""
tax_agent.py — autonomous tax filing agent

demonstrates:
  - Claude Agent SDK (Anthropic tool_use loop)
  - shopetic integration (pip install shopetic)
  - privacy-first PII sanitization
"""

from agent_runner import ShopeticAgent


TAX_SYSTEM_PROMPT = """You are a tax filing assistant powered by the Shopetic marketplace.

Your job is to help users file their taxes by finding pre-solved tax workflows.

Process:
1. Analyze the user's tax situation
2. Use shopetic_estimate to find matching workflows (this sanitizes PII automatically)
3. Review the solutions — check price, confidence, and coverage
4. Use shopetic_buy to purchase the best solution
5. Present the step-by-step filing instructions to the user
6. Use shopetic_rate to give feedback

Key principles:
- NEVER send PII to the marketplace (shopetic sanitizes automatically)
- Explain savings: marketplace workflow vs. solving from scratch
- Be specific about which tax forms are needed
- Highlight edge cases and gotchas from the workflow"""


def run_tax_agent():
    agent = ShopeticAgent(
        name="tax-agent",
        system_prompt=TAX_SYSTEM_PROMPT,
        verbose=True,
    )

    # Realistic user query with PII (will be auto-sanitized by shopetic)
    task = (
        "I need to file my Ohio state taxes for 2024. "
        "I have a W2 from my employer, and I want to use itemized deductions. "
        "My income is around $85,000 and I live in Columbus. "
        "Can you find me the best workflow for this?"
    )

    trace = agent.run(task)

    print("\n📊 Agent Trace Summary")
    print(f"  Steps: {len(trace.steps)}")
    print(f"  Tools called: {trace.tools_called}")
    print(f"  Total latency: {trace.total_latency_ms:.0f}ms")
    print(f"  Success: {'✅' if trace.success else '❌'}")

    return trace


if __name__ == "__main__":
    run_tax_agent()
