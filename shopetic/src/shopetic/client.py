"""
ShopeticClient — the core HTTP client for the Shopetic Agent Workflow Marketplace.

Usage:
    from shopetic import ShopeticClient

    client = ShopeticClient(api_key="sk_...")

    # estimate — free, no credits spent
    estimate = client.estimate("File Ohio 2024 taxes with W2 and itemized deductions")

    # buy the best solution
    receipt = client.buy(estimate.session_id, estimate.best_solution.solution_id)

    # rate after use
    client.rate(receipt.execution_plan.workflows[0].workflow_id, rating=5)
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Union

import requests

from shopetic.exceptions import (
    AuthenticationError,
    InsufficientCreditsError,
    ShopeticError,
    RateLimitError,
    ServerError,
    SessionExpiredError,
    WorkflowNotFoundError,
)
from shopetic.models import (
    BalanceInfo,
    EstimateResult,
    HealthStatus,
    PurchaseReceipt,
    RateResult,
    SearchResult,
    Workflow,
)


_DEFAULT_BASE_URL = "https://api.shopetic.ai"
_ENV_API_KEY = "SHOPETIC_API_KEY"
_ENV_BASE_URL = "SHOPETIC_API_URL"

# retry config
_MAX_RETRIES = 3
_RETRY_BACKOFF = 0.5


class ShopeticClient:
    """
    HTTP client for the Shopetic Agent Workflow Marketplace.

    Provides typed methods for every API endpoint with automatic
    retry, error handling, and response parsing.

    Args:
        api_key: Your Shopetic API key (starts with ``sk_``). Falls back to
                 the ``SHOPETIC_API_KEY`` environment variable.
        base_url: Override the API base URL. Defaults to ``SHOPETIC_API_URL``
                  env var or ``https://api.shopetic.ai``.
        user_id: User identifier for billing. Defaults to ``"default_user"``.
        timeout: Request timeout in seconds.
        max_retries: Number of retries on transient failures.

    Example::

        from shopetic import ShopeticClient

        client = ShopeticClient()  # uses SHOPETIC_API_KEY env var

        results = client.search(task_type="tax_filing", state="ohio")

        estimate = client.estimate("File Ohio 2024 taxes")
        print(f"Best solution: {estimate.best_solution.pricing.total_cost_tokens} tokens")

        receipt = client.buy(estimate.session_id, estimate.best_solution.solution_id)
        for wf in receipt.execution_plan.workflows:
            print(f"  Execute: {wf.workflow_title}")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        user_id: str = "default_user",
        timeout: int = 30,
        max_retries: int = _MAX_RETRIES,
    ):
        self.api_key = api_key or os.environ.get(_ENV_API_KEY, "")
        self.base_url = (base_url or os.environ.get(_ENV_BASE_URL, _DEFAULT_BASE_URL)).rstrip("/")
        self.user_id = user_id
        self.timeout = timeout
        self.max_retries = max_retries

        self._session = requests.Session()
        self._session.headers.update({
            "Content-Type": "application/json",
            "User-Agent": "shopetic-python/1.0.0",
        })
        if self.api_key:
            self._session.headers["Authorization"] = f"Bearer {self.api_key}"

    # ──────────────────────────────────────────────────────────────────────
    # internal HTTP helpers
    # ──────────────────────────────────────────────────────────────────────

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _request(
        self,
        method: str,
        path: str,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """make an HTTP request w/ retry logic and error mapping."""
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries):
            try:
                response = self._session.request(
                    method=method,
                    url=self._url(path),
                    json=json,
                    params=params,
                    timeout=self.timeout,
                )
                return self._handle_response(response)

            except (requests.ConnectionError, requests.Timeout) as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    time.sleep(_RETRY_BACKOFF * (2 ** attempt))
                    continue
                raise ServerError(
                    f"Connection failed after {self.max_retries} attempts: {e}",
                    status_code=503,
                )

            except ShopeticError:
                raise

            except Exception as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    time.sleep(_RETRY_BACKOFF * (2 ** attempt))
                    continue

        raise ServerError(f"Request failed: {last_error}")

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        """parse response and raise appropriate errors."""
        try:
            data = response.json()
        except ValueError:
            data = {"error": response.text}

        if response.status_code == 200:
            return data

        error_msg = data.get("error", response.text)

        if response.status_code == 401:
            raise AuthenticationError(error_msg)
        elif response.status_code == 402:
            raise InsufficientCreditsError(
                error_msg,
                balance=data.get("balance", 0),
                cost=data.get("cost", 0),
            )
        elif response.status_code == 404:
            raise WorkflowNotFoundError(data.get("workflow_id", "unknown"))
        elif response.status_code == 410:
            raise SessionExpiredError(data.get("session_id", "unknown"))
        elif response.status_code == 429:
            raise RateLimitError(retry_after=response.headers.get("Retry-After"))
        elif response.status_code >= 500:
            raise ServerError(error_msg, status_code=response.status_code)
        else:
            raise ShopeticError(error_msg, status_code=response.status_code, response=data)

    # ──────────────────────────────────────────────────────────────────────
    # health
    # ──────────────────────────────────────────────────────────────────────

    def health(self) -> HealthStatus:
        data = self._request("GET", "/health")
        return HealthStatus(**data)

    # ──────────────────────────────────────────────────────────────────────
    # search
    # ──────────────────────────────────────────────────────────────────────

    def search(
        self,
        query: Optional[str] = None,
        task_type: Optional[str] = None,
        state: Optional[str] = None,
        year: Optional[int] = None,
        location: Optional[str] = None,
        top_k: int = 10,
        **filters: Any,
    ) -> List[Workflow]:
        """hybrid search (kNN + BM25) across the workflow marketplace."""
        body: Dict[str, Any] = {}
        if query:
            body["query"] = query
        if task_type:
            body["task_type"] = task_type
        if state:
            body["state"] = state
        if year:
            body["year"] = year
        if location:
            body["location"] = location
        body.update(filters)

        data = self._request("POST", "/api/search", json=body)
        results = data.get("results", [])
        return [Workflow(**r) for r in results]

    def list_workflows(self) -> List[Workflow]:
        data = self._request("GET", "/api/workflows")
        workflows = data.get("workflows", [])
        return [Workflow(**w) for w in workflows]

    def get_workflow(self, workflow_id: str) -> Workflow:
        data = self._request("GET", f"/api/pricing/{workflow_id}")
        return Workflow(**data)

    # ──────────────────────────────────────────────────────────────────────
    # estimate (phase 1 — free)
    # ──────────────────────────────────────────────────────────────────────

    def estimate(
        self,
        query: str,
        context: Optional[Dict[str, Any]] = None,
        top_k: int = 5,
    ) -> EstimateResult:
        """estimate pricing and search for solutions — free, no credits spent."""
        body: Dict[str, Any] = {"query": query, "top_k": top_k}
        if context:
            body["context"] = context

        data = self._request("POST", "/api/estimate", json=body)
        return EstimateResult(**data)

    # ──────────────────────────────────────────────────────────────────────
    # buy (phase 2 — costs credits)
    # ──────────────────────────────────────────────────────────────────────

    def buy(
        self,
        session_id: str,
        solution_id: str,
    ) -> PurchaseReceipt:
        """purchase a solution and receive the full execution plan."""
        body = {"session_id": session_id, "solution_id": solution_id}
        data = self._request("POST", "/api/buy", json=body)
        return PurchaseReceipt(**data)

    # ──────────────────────────────────────────────────────────────────────
    # rate
    # ──────────────────────────────────────────────────────────────────────

    def rate(
        self,
        workflow_id: str,
        rating: Optional[int] = None,
        vote: Optional[str] = None,
    ) -> RateResult:
        """rate a workflow after use (1-5 stars or up/down vote)."""
        body: Dict[str, Any] = {"workflow_id": workflow_id}
        if rating is not None:
            body["rating"] = rating
        if vote is not None:
            body["vote"] = vote

        data = self._request("POST", "/api/feedback", json=body)
        return RateResult(**data)

    # ──────────────────────────────────────────────────────────────────────
    # commerce
    # ──────────────────────────────────────────────────────────────────────

    def balance(self) -> BalanceInfo:
        data = self._request("GET", "/api/commerce/balance", params={"user_id": self.user_id})
        return BalanceInfo(**data)

    def deposit(self, amount: int) -> Dict[str, Any]:
        return self._request(
            "POST", "/api/commerce/deposit",
            json={"user_id": self.user_id, "amount": amount},
        )

    # ──────────────────────────────────────────────────────────────────────
    # privacy
    # ──────────────────────────────────────────────────────────────────────

    def sanitize(self, raw_query: Dict[str, Any]) -> Dict[str, Any]:
        """preview PII sanitization w/o making a real query."""
        return self._request("POST", "/api/sanitize", json={"raw_query": raw_query})

    # ──────────────────────────────────────────────────────────────────────
    # direct purchase (simpler flow, no estimate)
    # ──────────────────────────────────────────────────────────────────────

    def purchase(self, workflow_id: str) -> Dict[str, Any]:
        return self._request(
            "POST", "/api/purchase",
            json={"workflow_id": workflow_id, "user_id": self.user_id},
        )

    # ──────────────────────────────────────────────────────────────────────
    # agent chat
    # ──────────────────────────────────────────────────────────────────────

    def chat(self, message: str) -> Dict[str, Any]:
        """send a message to the Claude-powered marketplace agent."""
        return self._request(
            "POST", "/api/agent/chat",
            json={"message": message},
        )

    def reset_agent(self) -> Dict[str, Any]:
        return self._request("POST", "/api/agent/reset")

    # ──────────────────────────────────────────────────────────────────────
    # convenience: one-shot solve
    # ──────────────────────────────────────────────────────────────────────

    def solve(
        self,
        query: str,
        context: Optional[Dict[str, Any]] = None,
        auto_buy: bool = True,
        max_cost: Optional[int] = None,
    ) -> Union[PurchaseReceipt, EstimateResult]:
        """one-shot: estimate + auto-buy the best solution."""
        estimate = self.estimate(query, context=context)

        if not estimate.solutions:
            return estimate

        best = estimate.best_solution
        if not best:
            return estimate

        if not auto_buy:
            return estimate

        if max_cost is not None and best.pricing.total_cost_tokens > max_cost:
            return estimate

        return self.buy(estimate.session_id, best.solution_id)

    # ──────────────────────────────────────────────────────────────────────
    # repr
    # ──────────────────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        masked_key = f"{self.api_key[:6]}...{self.api_key[-4:]}" if len(self.api_key) > 10 else "***"
        return f"ShopeticClient(base_url={self.base_url!r}, api_key={masked_key!r})"
