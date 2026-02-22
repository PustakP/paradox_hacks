"""
shopetic — SDK for the Shopetic Agent Workflow Marketplace.

Add pre-solved reasoning workflows to any AI agent in 3 lines:

    from shopetic import ShopeticClient

    client = ShopeticClient(api_key="sk_...")
    result = client.estimate("File Ohio 2024 taxes with W2 and itemized deductions")

Or expose tools directly to your Claude/OpenAI agent:

    from shopetic import ShopeticTools

    tools = ShopeticTools(api_key="sk_...")
    tool_definitions = tools.to_anthropic()  # or tools.to_openai()
"""

from shopetic.client import ShopeticClient
from shopetic.tools import ShopeticTools
from shopetic.models import (
    Workflow,
    Solution,
    EstimateResult,
    PurchaseReceipt,
    RateResult,
    SearchResult,
    Subtask,
)
from shopetic.exceptions import (
    ShopeticError,
    AuthenticationError,
    InsufficientCreditsError,
    WorkflowNotFoundError,
    RateLimitError,
    ServerError,
)

__version__ = "1.0.0"
__all__ = [
    # core
    "ShopeticClient",
    "ShopeticTools",
    # models
    "Workflow",
    "Solution",
    "EstimateResult",
    "PurchaseReceipt",
    "RateResult",
    "SearchResult",
    "Subtask",
    # errors
    "ShopeticError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "WorkflowNotFoundError",
    "RateLimitError",
    "ServerError",
]
